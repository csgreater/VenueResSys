# 场地预约系统

轻量级场地预约管理系统，基于 Flask + SQLite，适合低频使用场景。

## 快速部署

### 1. 安装依赖
```bash
pip3 install flask
```

### 2. 启动服务
```bash
cd venue-booking-system
python3 server.py
```
服务默认运行在 `http://0.0.0.0:5000`

### 3. 云服务器部署（生产环境）

推荐使用 gunicorn + nginx：

```bash
# 安装 gunicorn
pip3 install gunicorn

# 启动（4个工作进程）
gunicorn -w 4 -b 0.0.0.0:5000 server:app

# 或使用 systemd 服务（推荐）
```

**systemd 服务配置** `/etc/systemd/system/venue-booking.service`：
```ini
[Unit]
Description=Venue Booking System
After=network.target

[Service]
User=www-data
WorkingDirectory=/opt/venue-booking-system
ExecStart=/usr/bin/gunicorn -w 2 -b 127.0.0.1:5000 server:app
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable venue-booking
sudo systemctl start venue-booking
```

**Nginx 反向代理**：
```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

## 默认管理员账号

- 用户名：`admin`
- 密码：`admin123`
- ⚠️ 首次登录后请立即修改密码

## 功能说明

### 用户端
- 📋 查看可用场地
- 📝 在线提交预约申请（按小时/半天）
- 🔍 查询预约状态
- ❌ 取消待审核的预约

### 管理端
- 📊 统计概览（待审核数、今日预约等）
- ✅ 审核预约（通过/驳回）
- 🏟️ 场地管理（增删改查）
- 🏷️ 场地类型配置（自定义预约单位）
- 🔑 修改管理员密码

### 业务规则
- 已审核通过的时段不可重复预约，显示为"已占用"
- 仅待审核状态的预约可以修改或取消
- 删除场地类型前需确保该类型下无场地
- 删除场地前需确保无未完成的预约

## 技术架构

```
venue-booking-system/
├── server.py          # Flask 后端（API + 静态文件服务）
├── static/
│   └── index.html     # 单页前端应用（无框架依赖）
└── booking.db         # SQLite 数据库（自动创建）
```

- **后端**：Python Flask + SQLite（WAL模式）
- **前端**：原生 HTML/CSS/JS 单页应用
- **数据库**：SQLite（零配置，适合低频场景）
- **资源占用**：内存约 30-50MB，空闲时 CPU 接近 0%
