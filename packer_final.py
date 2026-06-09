
#!/usr/bin/env python3
"""集装箱装柜优化 - 分层贪心 + 行布局优化 + 空间索引"""

import json, math, sys, os, time, random
from dataclasses import dataclass
from typing import List, Tuple, Optional, Set
from collections import defaultdict

CONTAINERS = {
    "40GP": {"l": 12032, "w": 2350, "h": 2390, "name": "40GP"},
    "40HQ": {"l": 12032, "w": 2350, "h": 2690, "name": "40HQ"},
}

@dataclass
class Cargo:
    name: str; l: int; w: int; h: int; wt: float; qty: int
    @property
    def vol(self): return self.l*self.w*self.h

@dataclass
class Slot:
    name: str; x: int; y: int; z: int
    lx: int; ly: int; lz: int; wt: float; rot: bool
    def as_dict(self):
        return {"name":self.name,"x":self.x,"y":self.y,"z":self.z,
                "lx":self.lx,"ly":self.ly,"lz":self.lz,"wt":self.wt,"rot":self.rot}

class SpaceIdx:
    def __init__(self, L, W, H, cell=600):
        self.L,self.W,self.H = L,W,H; self.c=cell
        self.gx=(L+cell-1)//cell; self.gy=(W+cell-1)//cell
        self.grid=[[[] for _ in range(self.gy)] for _ in range(self.gx)]
    def add(self, s:Slot):
        x0=max(0,s.x//self.c); y0=max(0,s.y//self.c)
        x1=min(self.gx,(s.x+s.lx+self.c-1)//self.c)
        y1=min(self.gy,(s.y+s.ly+self.c-1)//self.c)
        for i in range(x0,x1):
            for j in range(y0,y1): self.grid[i][j].append(s)
    def hit(self, x,y,z,lx,ly,lz):
        x0=max(0,x//self.c); y0=max(0,y//self.c)
        x1=min(self.gx,(x+lx+self.c-1)//self.c)
        y1=min(self.gy,(y+ly+self.c-1)//self.c)
        seen=set()
        for i in range(x0,x1):
            for j in range(y0,y1):
                for s in self.grid[i][j]:
                    if id(s) in seen: continue
                    seen.add(id(s))
                    if (x<s.x+s.lx and x+lx>s.x and y<s.y+s.ly and y+ly>s.y
                        and z<s.z+s.lz and z+lz>s.z): return True
        return False

class HMap:
    def __init__(self, L, W, res=50):
        self.L,self.W,self.res = L,W,res
        self.gx=(L+res-1)//res; self.gy=(W+res-1)//res
        self.g=[[0]*self.gy for _ in range(self.gx)]
    def _clip(self,x,y,lx,ly):
        x0=max(0,x//self.res); y0=max(0,y//self.res)
        x1=min(self.gx,(x+lx+self.res-1)//self.res)
        y1=min(self.gy,(y+ly+self.res-1)//self.res)
        return x0,y0,x1,y1
    def max_h(self,x,y,lx,ly):
        x0,y0,x1,y1=self._clip(x,y,lx,ly)
        return max((self.g[i][j] for i in range(x0,x1) for j in range(y0,y1)),default=0)
    def sup_ratio(self,x,y,lx,ly,z):
        x0,y0,x1,y1=self._clip(x,y,lx,ly); sup=tot=0
        for i in range(x0,x1):
            for j in range(y0,y1):
                cx0=max(x,i*self.res); cy0=max(y,j*self.res)
                cx1=min(x+lx,(i+1)*self.res); cy1=min(y+ly,(j+1)*self.res)
                if cx1<=cx0 or cy1<=cy0: continue
                a=(cx1-cx0)*(cy1-cy0); tot+=a
                if abs(self.g[i][j]-z)<=2: sup+=a
        return sup/tot if tot>0 else 1.0
    def fill(self,x,y,lx,ly,h):
        x0,y0,x1,y1=self._clip(x,y,lx,ly)
        for i in range(x0,x1):
            row=self.g[i]
            for j in range(y0,y1):
                if h>row[j]: row[j]=h

class Packer:
    SUP_MIN = 0.70; H_TOL = 10
    NUM_TRIALS = 4

    def __init__(self, spec):
        self.L,self.W,self.H = spec["l"],spec["w"],spec["h"]
        self.name = spec["name"]
        self.vol = (self.L*self.W*self.H)/1e9

    def _stable(self, hm, x, y, z, lx, ly):
        if z==0: return True
        return hm.sup_ratio(x,y,lx,ly,z) >= self.SUP_MIN

    def _hit(self, si, x, y, z, lx, ly, lz):
        return si.hit(x,y,z,lx,ly,lz)

    def _optimal_rows(self, items):
        """对同尺寸货物计算最优行布局 (每层最多件数)"""
        if not items: return [], 0
        item = items[0]
        opts = []
        for rot in [False, True]:
            ly = item.l if rot else item.w
            lx = item.w if rot else item.l
            n_per_row = self.L // lx
            n_rows = self.W // ly
            total = n_per_row * n_rows
            opts.append((ly, lx, n_per_row, n_rows, rot, total))
        # 混合行: 两种行宽组合
        opts2 = []
        for (ly_a, lx_a, npr_a, nr_a, rot_a, _), (ly_b, lx_b, npr_b, nr_b, rot_b, _) in [
            (opts[0], opts[1]), (opts[1], opts[0])]:
            for na in range(nr_a + 1):
                for nb in range(nr_b + 1):
                    w = na*ly_a + nb*ly_b
                    if w <= self.W:
                        total = na*npr_a + nb*npr_b
                        layout = []
                        y = 0
                        for _ in range(na):
                            layout.append((ly_a, lx_a, npr_a, rot_a))
                            y += ly_a
                        for _ in range(nb):
                            layout.append((ly_b, lx_b, npr_b, rot_b))
                            y += ly_b
                        opts2.append((total, layout))
        if opts2:
            opts2.sort(key=lambda x: x[0], reverse=True)
            best_total, best_layout = opts2[0]
            if best_total > max(o[5] for o in opts):
                return best_layout, best_total
        best = max(opts, key=lambda o: o[5])
        layout = [(best[0], best[1], best[2], best[4])] * best[3]
        return layout, best[5]

    def _pack_rows(self, items, hm, si, layout, x=0):
        """按行布局放置一层货物"""
        placed = []
        y = 0
        for ly, lx, npr, rot in layout:
            if y + ly > self.W: break
            z_base = hm.max_h(x, y, lx, ly)
            # 找这一行可用的货物
            cargo = None
            for it in items:
                if it.qty <= 0: continue
                if ((rot and it.l==ly and it.w==lx) or (not rot and it.l==lx and it.w==ly)):
                    cargo = it; break
            if not cargo: break
            for col in range(npr):
                if cargo.qty <= 0: break
                sx = x + col*lx
                z = hm.max_h(sx, y, lx, ly)
                lz_ = cargo.h
                if z + lz_ > self.H: continue
                if z > z_base + 10: continue  # 保持层平整
                if not self._stable(hm, sx, y, z, lx, ly): continue
                if self._hit(si, sx, y, z, lx, ly, cargo.h): continue
                s = Slot(cargo.name, sx, y, z, lx, ly, cargo.h, cargo.wt, rot)
                si.add(s); hm.fill(sx, y, lx, ly, z+cargo.h)
                placed.append(s); cargo.qty -= 1
                z_base = max(z_base, z+cargo.h)
            y += ly
        return placed

    def _pack_greedy(self, items, hm, si):
        """逐件贪心放置"""
        placed = []
        items_s = sorted([it for it in items if it.qty>0], key=lambda x: x.vol, reverse=True)
        for it in items_s:
            for rot in [False, True]:
                if it.qty <= 0: break
                lx=it.w if rot else it.l; ly=it.l if rot else it.w
                # 扫描
                step_x = max(50, lx//2)
                step_y = max(50, ly//2)
                for sx in range(0, self.L-lx+1, step_x):
                    for sy in range(0, self.W-ly+1, step_y):
                        z=hm.max_h(sx,sy,lx,ly)
                        if z+it.h>self.H: continue
                        if not self._stable(hm,sx,sy,z,lx,ly): continue
                        if self._hit(si,sx,sy,z,lx,ly,it.h): continue
                        s=Slot(it.name,sx,sy,z,lx,ly,it.h,it.wt,rot)
                        si.add(s); hm.fill(sx,sy,lx,ly,z+it.h)
                        placed.append(s); it.qty-=1
                        break
                    if it.qty<=0: break
        return placed

    def _group(self, items):
        items_s = sorted(items, key=lambda x: x.h, reverse=True)
        groups = defaultdict(list)
        for it in items_s:
            m=False
            for gh in list(groups.keys()):
                if abs(it.h-gh)<=self.H_TOL: groups[gh].append(it); m=True; break
            if not m: groups[it.h].append(it)
        return sorted(groups.items(), key=lambda kv: kv[0], reverse=True)

    def pack_once(self, cargo_list, seed=0):
        """单次打包"""
        rng = random.Random(seed)
        items = [Cargo(ct.name,ct.l,ct.w,ct.h,ct.wt,ct.qty) for ct in cargo_list]
        all_items = []
        for ct in items:
            for _ in range(ct.qty):
                all_items.append(Cargo(ct.name,ct.l,ct.w,ct.h,ct.wt,1))
        total = sum(ct.qty for ct in cargo_list)

        hm = HMap(self.L, self.W, res=50)
        si = SpaceIdx(self.L, self.W, self.H, cell=600)
        all_slots = []
        groups = self._group(all_items)

        for h, grp in groups:
            # 检查是否同尺寸 (可做行优化)
            dim_set = set()
            for it in grp:
                dim_set.add((it.l, it.w))
                dim_set.add((it.w, it.l))
            same_dims = len(dim_set) <= 2 and sum(it.qty for it in grp) >= 10

            if same_dims:
                layout, per_layer = self._optimal_rows(grp)
                while any(it.qty>0 for it in grp):
                    batch = self._pack_rows(grp, hm, si, layout)
                    if not batch: break
                    all_slots.extend(batch)
            else:
                all_slots.extend(self._pack_greedy(grp, hm, si))

        # 填缝
        remaining = [it for it in all_items if it.qty>0]
        all_slots.extend(self._pack_greedy(remaining, hm, si))

        placed_vol = sum(s.lx*s.ly*s.lz for s in all_slots)/1e9
        util = placed_vol/self.vol*100
        rotated = sum(1 for s in all_slots if s.rot)

        layers = defaultdict(lambda: {"n":0,"vol":0,"zr":[float('inf'),0]})
        for s in all_slots:
            k = s.z//100*100; layers[k]["n"]+=1
            layers[k]["vol"]+=s.lx*s.ly*s.lz/1e9
            layers[k]["zr"][0]=min(layers[k]["zr"][0],s.z)
            layers[k]["zr"][1]=max(layers[k]["zr"][1],s.z+s.lz)

        return {
            "ctr":self.name,"ctr_dim":f"{self.L}x{self.W}x{self.H}",
            "ctr_vol":round(self.vol,2),"total":total,
            "placed":len(all_slots),"unplaced":total-len(all_slots),
            "vol":round(placed_vol,2),"util":round(util,2),
            "target_ok":(self.name=="40GP" and placed_vol>=55)or(self.name=="40HQ" and placed_vol>=65),
            "rot_pct":round(rotated/max(1,len(all_slots))*100,1),
            "layers":dict(sorted(layers.items())),
            "slots":[s.as_dict() for s in all_slots],
        }

    def pack(self, cargo_list):
        best=None
        for i in range(self.NUM_TRIALS):
            r = self.pack_once(cargo_list, seed=i*137+42)
            if best is None or r["vol"]>best["vol"]:
                best=r
        return best

def load_cargo(path):
    with open(path) as f: data=json.load(f)
    return [Cargo(it["name"],it["length"],it["width"],it["height"],
                  it["weight"],it["quantity"]) for it in data["cargo"]]

def print_result(r):
    ok="YES" if r["target_ok"] else "NO"
    print("="*60)
    print(f"  {r['ctr']} ({r['ctr_dim']}) 容积:{r['ctr_vol']}m3")
    print(f"  装入:{r['placed']}/{r['total']}件, {r['vol']}m3 ({r['util']}%)")
    print(f"  目标:{ok}  旋转:{r['rot_pct']}%")
    print("="*60)
    for z,info in sorted(r["layers"].items()):
        zr=info["zr"]; print(f"  z={z}: {info['n']}件 {info['vol']:.2f}m3 [{zr[0]}-{zr[1]}]")

def main():
    if len(sys.argv)<2:
        print("用法: python packer_final.py <cargo.json> [40GP|40HQ]"); sys.exit(1)
    inp=sys.argv[1]; ctr=sys.argv[2] if len(sys.argv)>2 else "40GP"
    if ctr not in CONTAINERS:
        print(f"未知: {ctr}"); sys.exit(1)
    cargo=load_cargo(inp)
    tv=sum(c.l*c.w*c.h*c.qty/1e9 for c in cargo); ti=sum(c.qty for c in cargo)
    print(f"\n  读取: {len(cargo)}种, {ti}件, {tv:.2f}m3")
    t0=time.time()
    pk=Packer(CONTAINERS[ctr]); r=pk.pack(cargo)
    print(f"  耗时: {time.time()-t0:.1f}s")
    print_result(r)

if __name__=="__main__": main()
