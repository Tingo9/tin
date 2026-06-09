#!/usr/bin/env python3
"""集装箱装柜 Web 服务 - Flask API + 前端"""

import sys, os, json, io, csv
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from packer_final import Packer, CONTAINERS, Cargo

from flask import Flask, render_template, request, jsonify, send_file

app = Flask(__name__)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/pack', methods=['POST'])
def api_pack():
    """执行装柜计算"""
    data = request.get_json()
    if not data or 'cargo' not in data:
        return jsonify({"error": "缺少 cargo 数据"}), 400

    container_type = data.get('container', '40GP')
    if container_type not in CONTAINERS:
        return jsonify({"error": f"未知箱型: {container_type}"}), 400

    # 解析货物
    cargo_list = []
    errors = []
    for i, item in enumerate(data['cargo']):
        try:
            name = str(item.get('name', f'货品{i+1}'))
            l = int(item.get('length', 0))
            w = int(item.get('width', 0))
            h = int(item.get('height', 0))
            wt = float(item.get('weight', 0))
            qty = int(item.get('quantity', 0))
            if l <= 0 or w <= 0 or h <= 0 or qty <= 0:
                errors.append(f"第{i+1}行数据无效")
                continue
            cargo_list.append(Cargo(name, l, w, h, wt, qty))
        except (ValueError, TypeError):
            errors.append(f"第{i+1}行数据格式错误")
            continue

    if not cargo_list:
        return jsonify({"error": "没有有效的货物数据", "detail": errors}), 400

    # 执行打包
    pk = Packer(CONTAINERS[container_type])
    result = pk.pack(cargo_list)

    # 构建响应
    return jsonify({
        "container": result["ctr"],
        "container_dim": result["ctr_dim"],
        "container_vol": result["ctr_vol"],
        "total_items": result["total"],
        "placed_items": result["placed"],
        "unplaced_items": result["unplaced"],
        "placed_vol": result["vol"],
        "utilization": result["util"],
        "target_ok": result["target_ok"],
        "rot_pct": result["rot_pct"],
        "layers": result["layers"],
        "slots": result["slots"],
        "errors": errors if errors else None
    })

@app.route('/api/export', methods=['POST'])
def api_export():
    """导出结果为 CSV"""
    data = request.get_json()
    if not data or 'slots' not in data:
        return jsonify({"error": "无数据"}), 400

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['名称', 'X(mm)', 'Y(mm)', 'Z(mm)', '长(mm)', '宽(mm)', '高(mm)', '重量(kg)', '旋转'])
    for s in data['slots']:
        writer.writerow([s['name'], s['x'], s['y'], s['z'],
                         s['lx'], s['ly'], s['lz'], s['wt'], '是' if s['rot'] else '否'])

    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8-sig')),
        mimetype='text/csv',
        as_attachment=True,
        download_name='container_result.csv'
    )

if __name__ == '__main__':
    import os; app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5100)), debug=False)
