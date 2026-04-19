#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
场地预约系统 - 后端服务
轻量级 Flask + SQLite 方案，适合低频使用场景
"""

import os
import json
import hashlib
import sqlite3
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, request, jsonify, send_from_directory, g

app = Flask(__name__, static_folder='static')
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'booking.db')
SECRET_KEY = os.environ.get('SECRET_KEY', 'venue-booking-secret-key-2024')


# ==================== 数据库工具 ====================

def get_db():
    """获取数据库连接"""
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db():
    """初始化数据库表结构"""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    cursor = conn.cursor()

    # 管理员表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admin (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        )
    ''')

    # 场地类型表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS venue_type (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            booking_unit TEXT NOT NULL DEFAULT 'hour',
            description TEXT DEFAULT '',
            sort_order INTEGER DEFAULT 0,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        )
    ''')

    # 场地表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS venue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type_id INTEGER NOT NULL,
            capacity INTEGER DEFAULT 0,
            location TEXT DEFAULT '',
            description TEXT DEFAULT '',
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (type_id) REFERENCES venue_type(id)
        )
    ''')

    # 预约申请表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS booking (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            venue_id INTEGER NOT NULL,
            applicant_name TEXT NOT NULL,
            applicant_phone TEXT DEFAULT '',
            applicant_dept TEXT DEFAULT '',
            booking_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            purpose TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            admin_remark TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            updated_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (venue_id) REFERENCES venue(id)
        )
    ''')

    # 插入默认管理员（密码: admin123）
    default_pwd = hashlib.sha256('admin123'.encode()).hexdigest()
    cursor.execute(
        "INSERT OR IGNORE INTO admin (username, password_hash) VALUES (?, ?)",
        ('admin', default_pwd)
    )

    # 插入默认场地类型
    cursor.execute("SELECT COUNT(*) FROM venue_type")
    if cursor.fetchone()[0] == 0:
        default_types = [
            ('会议室', 'hour', '适合会议、讨论等，按小时预约', 1),
            ('多功能厅', 'hour', '大型活动场地，按小时预约', 2),
            ('运动场', 'half_day', '体育活动场地，按半天预约', 3),
            ('培训室', 'hour', '培训教学场地，按小时预约', 4),
        ]
        cursor.executemany(
            "INSERT INTO venue_type (name, booking_unit, description, sort_order) VALUES (?,?,?,?)",
            default_types
        )

    conn.commit()
    conn.close()
    print("✓ 数据库初始化完成")


# ==================== 认证工具 ====================

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def admin_required(f):
    """管理员认证装饰器"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not token:
            return jsonify({'error': '未登录'}), 401
        try:
            # 简单token验证（基于session的token）
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, username FROM admin WHERE id = ?",
                (int(token),)
            )
            admin = cursor.fetchone()
            conn.close()
            if not admin:
                return jsonify({'error': '登录已过期'}), 401
            g.admin_id = admin[0]
            g.admin_name = admin[1]
        except (ValueError, Exception):
            return jsonify({'error': '无效的登录凭证'}), 401
        return f(*args, **kwargs)
    return decorated


# ==================== 认证接口 ====================

@app.route('/api/login', methods=['POST'])
def login():
    """管理员登录"""
    data = request.get_json()
    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not username or not password:
        return jsonify({'error': '请输入用户名和密码'}), 400

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, username FROM admin WHERE username = ? AND password_hash = ?",
        (username, hash_password(password))
    )
    admin = cursor.fetchone()
    conn.close()

    if admin:
        return jsonify({'token': str(admin[0]), 'username': admin[1]})
    return jsonify({'error': '用户名或密码错误'}), 401


@app.route('/api/admin/password', methods=['PUT'])
@admin_required
def change_password():
    """修改管理员密码"""
    data = request.get_json()
    old_pwd = data.get('old_password', '')
    new_pwd = data.get('new_password', '')

    if not old_pwd or not new_pwd:
        return jsonify({'error': '请输入原密码和新密码'}), 400
    if len(new_pwd) < 6:
        return jsonify({'error': '新密码至少6位'}), 400

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id FROM admin WHERE id = ? AND password_hash = ?",
        (g.admin_id, hash_password(old_pwd))
    )
    if not cursor.fetchone():
        conn.close()
        return jsonify({'error': '原密码错误'}), 400

    cursor.execute(
        "UPDATE admin SET password_hash = ? WHERE id = ?",
        (hash_password(new_pwd), g.admin_id)
    )
    conn.commit()
    conn.close()
    return jsonify({'message': '密码修改成功'})


# ==================== 场地类型接口 ====================

@app.route('/api/venue-types', methods=['GET'])
def get_venue_types():
    """获取所有场地类型"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM venue_type WHERE is_active = 1 ORDER BY sort_order"
    )
    types = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(types)


@app.route('/api/venue-types', methods=['POST'])
@admin_required
def create_venue_type():
    """创建场地类型"""
    data = request.get_json()
    name = data.get('name', '').strip()
    booking_unit = data.get('booking_unit', 'hour')
    description = data.get('description', '')

    if not name:
        return jsonify({'error': '请输入类型名称'}), 400
    if booking_unit not in ('hour', 'half_day'):
        return jsonify({'error': '预约单位无效'}), 400

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO venue_type (name, booking_unit, description) VALUES (?,?,?)",
        (name, booking_unit, description)
    )
    conn.commit()
    type_id = cursor.lastrowid
    conn.close()
    return jsonify({'id': type_id, 'message': '创建成功'}), 201


@app.route('/api/venue-types/<int:type_id>', methods=['PUT'])
@admin_required
def update_venue_type(type_id):
    """更新场地类型"""
    data = request.get_json()
    name = data.get('name', '').strip()
    booking_unit = data.get('booking_unit', 'hour')
    description = data.get('description', '')

    if not name:
        return jsonify({'error': '请输入类型名称'}), 400

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE venue_type SET name=?, booking_unit=?, description=? WHERE id=?",
        (name, booking_unit, description, type_id)
    )
    conn.commit()
    conn.close()
    return jsonify({'message': '更新成功'})


@app.route('/api/venue-types/<int:type_id>', methods=['DELETE'])
@admin_required
def delete_venue_type(type_id):
    """删除场地类型"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    # 检查是否有场地使用此类型
    cursor.execute("SELECT COUNT(*) FROM venue WHERE type_id = ?", (type_id,))
    if cursor.fetchone()[0] > 0:
        conn.close()
        return jsonify({'error': '该类型下还有场地，无法删除'}), 400
    cursor.execute("DELETE FROM venue_type WHERE id = ?", (type_id,))
    conn.commit()
    conn.close()
    return jsonify({'message': '删除成功'})


# ==================== 场地接口 ====================

@app.route('/api/venues', methods=['GET'])
def get_venues():
    """获取场地列表，支持按类型筛选"""
    type_id = request.args.get('type_id')
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    if type_id:
        cursor.execute('''
            SELECT v.*, vt.name as type_name, vt.booking_unit
            FROM venue v
            LEFT JOIN venue_type vt ON v.type_id = vt.id
            WHERE v.type_id = ? AND v.is_active = 1
            ORDER BY vt.sort_order, v.name
        ''', (type_id,))
    else:
        cursor.execute('''
            SELECT v.*, vt.name as type_name, vt.booking_unit
            FROM venue v
            LEFT JOIN venue_type vt ON v.type_id = vt.id
            WHERE v.is_active = 1
            ORDER BY vt.sort_order, v.name
        ''')

    venues = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(venues)


@app.route('/api/venues/<int:venue_id>', methods=['GET'])
def get_venue(venue_id):
    """获取单个场地详情"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('''
        SELECT v.*, vt.name as type_name, vt.booking_unit
        FROM venue v
        LEFT JOIN venue_type vt ON v.type_id = vt.id
        WHERE v.id = ?
    ''', (venue_id,))
    venue = cursor.fetchone()
    conn.close()

    if not venue:
        return jsonify({'error': '场地不存在'}), 404
    return jsonify(dict(venue))


@app.route('/api/venues', methods=['POST'])
@admin_required
def create_venue():
    """创建场地"""
    data = request.get_json()
    name = data.get('name', '').strip()
    type_id = data.get('type_id')
    capacity = data.get('capacity', 0)
    location = data.get('location', '').strip()
    description = data.get('description', '').strip()

    if not name:
        return jsonify({'error': '请输入场地名称'}), 400
    if not type_id:
        return jsonify({'error': '请选择场地类型'}), 400

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        """INSERT INTO venue (name, type_id, capacity, location, description)
           VALUES (?,?,?,?,?)""",
        (name, type_id, capacity, location, description)
    )
    conn.commit()
    venue_id = cursor.lastrowid
    conn.close()
    return jsonify({'id': venue_id, 'message': '创建成功'}), 201


@app.route('/api/venues/<int:venue_id>', methods=['PUT'])
@admin_required
def update_venue(venue_id):
    """更新场地信息"""
    data = request.get_json()
    name = data.get('name', '').strip()
    type_id = data.get('type_id')
    capacity = data.get('capacity', 0)
    location = data.get('location', '').strip()
    description = data.get('description', '').strip()

    if not name:
        return jsonify({'error': '请输入场地名称'}), 400

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        """UPDATE venue SET name=?, type_id=?, capacity=?, location=?, description=?
           WHERE id=?""",
        (name, type_id, capacity, location, description, venue_id)
    )
    conn.commit()
    conn.close()
    return jsonify({'message': '更新成功'})


@app.route('/api/venues/<int:venue_id>', methods=['DELETE'])
@admin_required
def delete_venue(venue_id):
    """删除场地"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    # 检查是否有未完成的预约
    cursor.execute(
        "SELECT COUNT(*) FROM booking WHERE venue_id = ? AND status IN ('pending','approved')",
        (venue_id,)
    )
    if cursor.fetchone()[0] > 0:
        conn.close()
        return jsonify({'error': '该场地有未完成的预约，无法删除'}), 400

    cursor.execute("UPDATE venue SET is_active = 0 WHERE id = ?", (venue_id,))
    conn.commit()
    conn.close()
    return jsonify({'message': '删除成功'})


# ==================== 预约接口 ====================

@app.route('/api/bookings', methods=['GET'])
def get_bookings():
    """获取预约列表，支持筛选"""
    venue_id = request.args.get('venue_id', type=int)
    date = request.args.get('date')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    status = request.args.get('status')
    page = request.args.get('page', 1, type=int)
    page_size = request.args.get('page_size', 20, type=int)

    conditions = []
    params = []

    if venue_id:
        conditions.append("b.venue_id = ?")
        params.append(venue_id)
    if date:
        conditions.append("b.booking_date = ?")
        params.append(date)
    if date_from:
        conditions.append("b.booking_date >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("b.booking_date <= ?")
        params.append(date_to)
    if status:
        conditions.append("b.status = ?")
        params.append(status)

    where_clause = " AND ".join(conditions) if conditions else "1=1"

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # 总数
    cursor.execute(f"SELECT COUNT(*) FROM booking b WHERE {where_clause}", params)
    total = cursor.fetchone()[0]

    # 分页数据
    offset = (page - 1) * page_size
    cursor.execute(f'''
        SELECT b.*, v.name as venue_name, v.location as venue_location
        FROM booking b
        LEFT JOIN venue v ON b.venue_id = v.id
        WHERE {where_clause}
        ORDER BY b.created_at DESC
        LIMIT ? OFFSET ?
    ''', params + [page_size, offset])

    bookings = [dict(row) for row in cursor.fetchall()]
    conn.close()

    return jsonify({
        'bookings': bookings,
        'total': total,
        'page': page,
        'page_size': page_size,
        'total_pages': (total + page_size - 1) // page_size
    })


@app.route('/api/bookings/schedule', methods=['GET'])
def get_schedule():
    """获取某场地某天的预约时段（用于日历显示繁忙状态）"""
    venue_id = request.args.get('venue_id', type=int)
    date = request.args.get('date')

    if not venue_id or not date:
        return jsonify({'error': '请提供场地ID和日期'}), 400

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('''
        SELECT b.id, b.start_time, b.end_time, b.applicant_name, b.purpose, b.status
        FROM booking b
        WHERE b.venue_id = ? AND b.booking_date = ? AND b.status = 'approved'
        ORDER BY b.start_time
    ''', (venue_id, date))

    slots = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify({'date': date, 'venue_id': venue_id, 'slots': slots})


@app.route('/api/bookings/check-conflict', methods=['POST'])
def check_conflict():
    """检查预约时间是否冲突"""
    data = request.get_json()
    venue_id = data.get('venue_id')
    booking_date = data.get('booking_date')
    start_time = data.get('start_time')
    end_time = data.get('end_time')
    exclude_id = data.get('exclude_id')  # 编辑时排除自身

    if not all([venue_id, booking_date, start_time, end_time]):
        return jsonify({'error': '参数不完整'}), 400

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    if exclude_id:
        cursor.execute('''
            SELECT COUNT(*) FROM booking
            WHERE venue_id = ? AND booking_date = ? AND status = 'approved'
            AND id != ?
            AND start_time < ? AND end_time > ?
        ''', (venue_id, booking_date, exclude_id, end_time, start_time))
    else:
        cursor.execute('''
            SELECT COUNT(*) FROM booking
            WHERE venue_id = ? AND booking_date = ? AND status = 'approved'
            AND start_time < ? AND end_time > ?
        ''', (venue_id, booking_date, end_time, start_time))

    conflict = cursor.fetchone()[0] > 0
    conn.close()
    return jsonify({'conflict': conflict})


@app.route('/api/bookings', methods=['POST'])
def create_booking():
    """提交预约申请"""
    data = request.get_json()
    venue_id = data.get('venue_id')
    applicant_name = data.get('applicant_name', '').strip()
    applicant_phone = data.get('applicant_phone', '').strip()
    applicant_org = data.get('applicant_org', '').strip()
    booking_date = data.get('booking_date')
    start_time = data.get('start_time')
    end_time = data.get('end_time')
    purpose = data.get('purpose', '').strip()

    # 参数验证
    if not all([venue_id, applicant_name, applicant_phone, applicant_org, booking_date, start_time, end_time]):
        return jsonify({'error': '请填写完整的预约信息'}), 400

    # 检查时间格式
    try:
        datetime.strptime(booking_date, '%Y-%m-%d')
        datetime.strptime(start_time, '%H:%M')
        datetime.strptime(end_time, '%H:%M')
    except ValueError:
        return jsonify({'error': '日期或时间格式不正确'}), 400

    if start_time >= end_time:
        return jsonify({'error': '结束时间必须晚于开始时间'}), 400

    # 检查冲突
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT COUNT(*) FROM booking
        WHERE venue_id = ? AND booking_date = ? AND status = 'approved'
        AND start_time < ? AND end_time > ?
    ''', (venue_id, booking_date, end_time, start_time))

    if cursor.fetchone()[0] > 0:
        conn.close()
        return jsonify({'error': '该时段已被预约，请选择其他时间'}), 409

    cursor.execute('''
        INSERT INTO booking (venue_id, applicant_name, applicant_phone, applicant_dept,
                            booking_date, start_time, end_time, purpose)
        VALUES (?,?,?,?,?,?,?,?)
    ''', (venue_id, applicant_name, applicant_phone, applicant_org,
          booking_date, start_time, end_time, purpose))
    conn.commit()
    booking_id = cursor.lastrowid
    conn.close()

    return jsonify({'id': booking_id, 'message': '预约申请已提交，请等待审核'}), 201


@app.route('/api/bookings/<int:booking_id>', methods=['PUT'])
def update_booking(booking_id):
    """更新预约申请（仅待审核状态可修改）"""
    data = request.get_json()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT status FROM booking WHERE id = ?", (booking_id,))
    booking = cursor.fetchone()

    if not booking:
        conn.close()
        return jsonify({'error': '预约不存在'}), 404

    if booking['status'] != 'pending':
        conn.close()
        return jsonify({'error': '仅待审核的预约可以修改'}), 400

    # 更新字段
    fields = []
    params = []
    updatable = ['applicant_name', 'applicant_phone', 'applicant_dept',
                 'booking_date', 'start_time', 'end_time', 'purpose']

    for field in updatable:
        if field in data:
            if field == 'applicant_dept' and 'applicant_org' in data:
                fields.append(f"applicant_dept = ?")
                params.append(data['applicant_org'].strip())
            else:
                fields.append(f"{field} = ?")
                params.append(data[field].strip() if isinstance(data[field], str) else data[field])

    if not fields:
        conn.close()
        return jsonify({'error': '没有需要更新的字段'}), 400

    # 如果更新了时间，检查冲突
    if 'start_time' in data or 'end_time' in data or 'booking_date' in data:
        new_date = data.get('booking_date')
        new_start = data.get('start_time')
        new_end = data.get('end_time')
        if not all([new_date, new_start, new_end]):
            conn.close()
            return jsonify({'error': '时间信息不完整'}), 400

        cursor.execute('''
            SELECT COUNT(*) FROM booking
            WHERE venue_id = (SELECT venue_id FROM booking WHERE id = ?)
            AND booking_date = ? AND status = 'approved'
            AND id != ? AND start_time < ? AND end_time > ?
        ''', (booking_id, new_date, booking_id, new_end, new_start))
        if cursor.fetchone()[0] > 0:
            conn.close()
            return jsonify({'error': '该时段已被预约'}), 409

    fields.append("updated_at = datetime('now','localtime')")
    params.append(booking_id)
    cursor.execute(f"UPDATE booking SET {', '.join(fields)} WHERE id = ?", params)
    conn.commit()
    conn.close()
    return jsonify({'message': '更新成功'})


@app.route('/api/bookings/<int:booking_id>', methods=['DELETE'])
def cancel_booking(booking_id):
    """取消预约（仅待审核状态可取消）"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE booking SET status='cancelled', updated_at=datetime('now','localtime') WHERE id=? AND status='pending'",
        (booking_id,)
    )
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': '无法取消（可能已审核或不存在）'}), 400
    conn.commit()
    conn.close()
    return jsonify({'message': '预约已取消'})


# ==================== 管理端审核接口 ====================

@app.route('/api/admin/bookings', methods=['GET'])
@admin_required
def admin_get_bookings():
    """管理端获取预约列表"""
    status = request.args.get('status')
    venue_id = request.args.get('venue_id', type=int)
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    keyword = request.args.get('keyword', '').strip()
    page = request.args.get('page', 1, type=int)
    page_size = request.args.get('page_size', 20, type=int)

    conditions = []
    params = []

    if status:
        conditions.append("b.status = ?")
        params.append(status)
    if venue_id:
        conditions.append("b.venue_id = ?")
        params.append(venue_id)
    if date_from:
        conditions.append("b.booking_date >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("b.booking_date <= ?")
        params.append(date_to)
    if keyword:
        conditions.append("(b.applicant_name LIKE ? OR b.purpose LIKE ? OR v.name LIKE ?)")
        params.extend([f'%{keyword}%', f'%{keyword}%', f'%{keyword}%'])

    where_clause = " AND ".join(conditions) if conditions else "1=1"

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute(f"SELECT COUNT(*) FROM booking b LEFT JOIN venue v ON b.venue_id=v.id WHERE {where_clause}", params)
    total = cursor.fetchone()[0]

    offset = (page - 1) * page_size
    cursor.execute(f'''
        SELECT b.*, v.name as venue_name, v.location as venue_location
        FROM booking b
        LEFT JOIN venue v ON b.venue_id = v.id
        WHERE {where_clause}
        ORDER BY b.created_at DESC
        LIMIT ? OFFSET ?
    ''', params + [page_size, offset])

    bookings = [dict(row) for row in cursor.fetchall()]
    conn.close()

    return jsonify({
        'bookings': bookings,
        'total': total,
        'page': page,
        'page_size': page_size,
        'total_pages': (total + page_size - 1) // page_size
    })


@app.route('/api/admin/bookings/<int:booking_id>/approve', methods=['POST'])
@admin_required
def approve_booking(booking_id):
    """审核通过"""
    data = request.get_json() or {}
    remark = data.get('remark', '').strip()

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # 检查预约状态
    cursor.execute("SELECT venue_id, booking_date, start_time, end_time, status FROM booking WHERE id = ?",
                   (booking_id,))
    booking = cursor.fetchone()
    if not booking:
        conn.close()
        return jsonify({'error': '预约不存在'}), 404
    if booking[4] != 'pending':
        conn.close()
        return jsonify({'error': '该预约不在待审核状态'}), 400

    # 再次检查冲突
    cursor.execute('''
        SELECT COUNT(*) FROM booking
        WHERE venue_id = ? AND booking_date = ? AND status = 'approved'
        AND id != ? AND start_time < ? AND end_time > ?
    ''', (booking[0], booking[1], booking_id, booking[3], booking[2]))

    if cursor.fetchone()[0] > 0:
        conn.close()
        return jsonify({'error': '该时段已被其他预约占用'}), 409

    cursor.execute('''
        UPDATE booking SET status='approved', admin_remark=?, updated_at=datetime('now','localtime')
        WHERE id=?
    ''', (remark, booking_id))
    conn.commit()
    conn.close()
    return jsonify({'message': '审核通过'})


@app.route('/api/admin/bookings/<int:booking_id>/reject', methods=['POST'])
@admin_required
def reject_booking(booking_id):
    """审核驳回"""
    data = request.get_json() or {}
    remark = data.get('remark', '').strip()

    if not remark:
        return jsonify({'error': '请填写驳回原因'}), 400

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE booking SET status='rejected', admin_remark=?, updated_at=datetime('now','localtime') WHERE id=? AND status='pending'",
        (remark, booking_id)
    )
    if cursor.rowcount == 0:
        conn.close()
        return jsonify({'error': '操作失败，预约可能已处理'}), 400
    conn.commit()
    conn.close()
    return jsonify({'message': '已驳回'})


# ==================== 统计接口 ====================

@app.route('/api/stats', methods=['GET'])
@admin_required
def get_stats():
    """获取系统统计信息"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM venue WHERE is_active=1")
    venue_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM booking WHERE status='pending'")
    pending_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM booking WHERE status='approved'")
    approved_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM booking WHERE status='rejected'")
    rejected_count = cursor.fetchone()[0]

    # 今日预约
    today = datetime.now().strftime('%Y-%m-%d')
    cursor.execute("SELECT COUNT(*) FROM booking WHERE booking_date=? AND status='approved'", (today,))
    today_count = cursor.fetchone()[0]

    conn.close()
    return jsonify({
        'venue_count': venue_count,
        'pending_count': pending_count,
        'approved_count': approved_count,
        'rejected_count': rejected_count,
        'today_count': today_count
    })


# ==================== 前端页面 ====================

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


@app.route('/<path:path>')
def static_files(path):
    return send_from_directory('static', path)


# ==================== 启动 ====================

if __name__ == '__main__':
    init_db()
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', '0') == '1'
    app.run(host='0.0.0.0', port=port, debug=debug)
