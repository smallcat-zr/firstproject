# 导入 Flask 核心类、渲染模板、处理请求、重定向、生成 url 路径、转为 json 格式、处理会话等
from flask import Flask, render_template, request, redirect, url_for, jsonify, session
# 导入操作轻量数据库 SQLite 的工具 SQLAlchemy
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, date, timedelta
# 导入 json 模块，用于处理 json 格式的数据
import json
# 导入处理 csv 文件的模块
import csv
import io
# 导入处理文件上传的模块，确保文件名安全
from werkzeug.utils import secure_filename
# 操作系统接口模块，管理附件存储路径
import os
import requests
import random
import string
import secrets
from sqlalchemy import func


# 创建 Flask 应用实例
app = Flask(__name__)
# 获取 app.py 所在的文件夹路径
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# 创建 instance 文件夹，存储数据库文件等实例数据
INSTANCE_FOLDER = os.path.join(BASE_DIR, 'instance')
# 定义上传文件的存储路径
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static/uploads')

# 确保文件夹存在
os.makedirs(INSTANCE_FOLDER, exist_ok=True)
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# 打印数据库路径用于调试
print("数据库路径:", os.path.join(INSTANCE_FOLDER, "todo.db"))

# app 是 Flask 类的一个应用实例，config 是 app 这个实例的一个属性，相当于字典，存储配置项
# 配置数据库 URI，连接 SQLite 数据库文件
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{os.path.join(INSTANCE_FOLDER, "todo.db")}'
# 配置数据库跟踪修改
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
# 配置上传文件存储路径
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
# 配置文件上传大小限制
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
# 配置会话密钥，用于加密会话数据
app.config['SECRET_KEY'] = os.urandom(24)
app.config['DEBUG_SMS_MODE'] = True

# 登录验证装饰器：没登录就自动跳转到登录页
def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # 检查是否登录
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# 创建 SQLAlchemy 实例，并将 Flask 应用实例 app 作为参数传递
db = SQLAlchemy(app)

# 定义 todo 模型类，其中每个属性对应数据库表的一个字段
class Todo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.String(200), nullable=False)
    note = db.Column(db.Text, nullable=True)  # 备注
    category = db.Column(db.String(50), default='life', nullable=False)  # 自定义分类
    priority = db.Column(db.String(10), default='medium', nullable=False)
    deadline = db.Column(db.Date, nullable=True)
    sort_order = db.Column(db.Integer, default=0)  # 排序
    completed = db.Column(db.Boolean, default=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    repeat_type = db.Column(db.String(20), default='none')  # 重复类型：none/daily/weekly/monthly
    parent_id = db.Column(db.Integer, db.ForeignKey('todo.id'), nullable=True)  # 父任务 ID
    attachment = db.Column(db.String(200), nullable=True)  # 附件文件名（只存文件名）
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)  # 关联用户

    # 关联子任务
    children = db.relationship('Todo', backref=db.backref('parent', remote_side=[id]))

    def __repr__(self):
        return f'<Todo {self.id}>'
    
    @property
    def is_expired(self):
        """判断任务是否已过期"""
        if self.deadline and not self.completed:
            return self.deadline < date.today()
        return False

    @property
    def is_near_deadline(self):
        """判断任务是否临近截止"""
        if self.deadline and not self.completed:
            tomorrow = date.today() + timedelta(days=1)
            return date.today() <= self.deadline <= tomorrow
        return False
    
    def to_dict(self):
        """将 Todo 模型对象转换为字典，适配 JSON/CSV 导出"""
        todo_dict = {
            'id': self.id,
            'content': self.content,
            'note': self.note,
            'category': self.category,
            'priority': self.priority,
            'sort_order': self.sort_order,
            'completed': self.completed,
            'repeat_type': self.repeat_type,
            'parent_id': self.parent_id,
            'attachment': self.attachment,
            'user_id': self.user_id
        }
        
        todo_dict['deadline'] = self.deadline.strftime('%Y-%m-%d') if self.deadline else None
        todo_dict['completed_at'] = self.completed_at.isoformat() if self.completed_at else None
        todo_dict['created_at'] = self.created_at.isoformat() if self.created_at else None
        todo_dict['updated_at'] = self.updated_at.isoformat() if self.updated_at else None
        return todo_dict

# 用户模型
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    phone = db.Column(db.String(11), unique=True, nullable=True)  # 手机号
    password_hash = db.Column(db.String(120), nullable=False)  # 存储密码哈希值
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)  # 最后登录时间
    avatar = db.Column(db.String(200), nullable=True)  # 头像路径

    def __repr__(self):
        return f'<User {self.username}>'

    def check_password(self, password):
        """检查密码是否正确"""
        from werkzeug.security import check_password_hash
        return check_password_hash(self.password_hash, password)

    def set_password(self, password):
        """设置密码（生成哈希）"""
        from werkzeug.security import generate_password_hash
        self.password_hash = generate_password_hash(password)

# 自定义分类模型
class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    icon = db.Column(db.String(50), default='bi-tag')
    color = db.Column(db.String(20), default='#f87aa7')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Category {self.name}>'
    
# 验证码模型
class VerificationCode(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(11), nullable=False)
    code = db.Column(db.String(6), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False)

    def __repr__(self):
        return f'<VerificationCode {self.phone}>'
    

# 扫码登录 token 模型
class ScanToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False)

    def __repr__(self):
        return f'<ScanToken {self.token}>'

# 登录记录模型
class LoginRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    login_time = db.Column(db.DateTime, default=datetime.utcnow)
    ip_address = db.Column(db.String(50), nullable=True)
    user_agent = db.Column(db.String(255), nullable=True)

    def __repr__(self):
        return f'<LoginRecord {self.user_id} {self.login_time}>'
    
# 用户设置模型
class UserSetting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    theme = db.Column(db.String(20), default='light')
    theme_color = db.Column(db.String(20), default='#66b2ff')
    reminder_enabled = db.Column(db.Boolean, default=True)
    notification_enabled = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f'<UserSetting {self.user_id}>'

# ==================== 验证码相关路由 ====================

@app.route('/send_verification_code', methods=['POST'])
def send_verification_code():
    try:
        phone = request.json.get('phone')
        if not phone or len(phone) != 11:
            return jsonify({'success': False, 'error': '手机号格式错误'})
        
        # 检查是否频繁发送
        recent_code = VerificationCode.query.filter(
            VerificationCode.phone == phone,
            VerificationCode.created_at > datetime.utcnow() - timedelta(minutes=1)
        ).first()
        if recent_code:
            return jsonify({'success': False, 'error': '请勿频繁发送验证码'})
        
        # 生成 6 位验证码
        code = ''.join(random.choices('0123456789', k=6))
        expires_at = datetime.utcnow() + timedelta(minutes=10)
        
        verification_code = VerificationCode(
            phone=phone,
            code=code,
            expires_at=expires_at
        )
        db.session.add(verification_code)
        db.session.commit()
        
        # 清理过期验证码
        VerificationCode.query.filter(
            VerificationCode.expires_at < datetime.utcnow()
        ).delete()
        db.session.commit()
        
        # 模拟发送短信（测试模式）
        print(f"【待办清单系统】向手机号 {phone} 发送验证码：{code}")
        
        response_data = {
            'success': True,
            'message': '验证码已发送，请注意查看控制台'
        }
        if app.config.get('DEBUG_SMS_MODE'):
            response_data['debug_code'] = code

        return jsonify(response_data)
    except Exception as e:
        db.session.rollback()
        print(f"发送验证码失败：{str(e)}")
        return jsonify({'success': False, 'error': '发送验证码失败'})
    
@app.route('/verify_code', methods=['POST'])
def verify_code():
    try:
        phone = request.json.get('phone')
        code = request.json.get('code')
        
        if not phone or not code:
            return jsonify({'success': False, 'error': '请填写手机号和验证码'})
        
        verification_code = VerificationCode.query.filter(
            VerificationCode.phone == phone,
            VerificationCode.code == code,
            VerificationCode.expires_at > datetime.utcnow(),
            VerificationCode.used == False
        ).first()
        
        if not verification_code:
            return jsonify({'success': False, 'error': '验证码错误或已过期'})
        
        token = secrets.token_urlsafe(32)
        return jsonify({'success': True, 'token': token})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': '验证验证码失败'})

@app.route('/register/phone', methods=['POST'])
def register_phone():
    try:
        phone = request.json.get('phone')
        code = request.json.get('code')
        username = request.json.get('username')
        password = request.json.get('password')
        confirm_password = request.json.get('confirm_password')
        
        if not all([phone, code, username, password, confirm_password]):
            return jsonify({'success': False, 'error': '请填写所有字段'})
        
        if password != confirm_password:
            return jsonify({'success': False, 'error': '两次输入的密码不一致'})
        
        if len(password) < 6:
            return jsonify({'success': False, 'error': '密码长度至少 6 位'})
        
        verification_code = VerificationCode.query.filter(
            VerificationCode.phone == phone,
            VerificationCode.code == code,
            VerificationCode.expires_at > datetime.utcnow(),
            VerificationCode.used == False
        ).first()
        
        if not verification_code:
            return jsonify({'success': False, 'error': '验证码错误或已过期'})
        
        verification_code.used = True
        db.session.commit()
        
        if User.query.filter_by(username=username).first():
            return jsonify({'success': False, 'error': '用户名已被注册'})
        
        if User.query.filter_by(phone=phone).first():
            return jsonify({'success': False, 'error': '手机号已被注册'})
        
        new_user = User(username=username, phone=phone)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()
        
        return jsonify({'success': True, 'message': '注册成功'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': '注册失败'})

# ==================== 扫码登录相关路由 ====================

@app.route('/scan/login')
def scan_login():
    try:
        token = secrets.token_urlsafe(32)
        expires_at = datetime.utcnow() + timedelta(minutes=5)
        
        scan_token = ScanToken(token=token, expires_at=expires_at)
        db.session.add(scan_token)
        db.session.commit()
        
        ScanToken.query.filter(ScanToken.expires_at < datetime.utcnow()).delete()
        db.session.commit()
        
        qr_content = f"http://3680ff3.r1.cpolar.top/scan/confirm?token={token}"
        
        return jsonify({
            'success': True,
            'token': token,
            'qr_content': qr_content,
            'expires_in': 600
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': '生成二维码失败'}), 500

@app.route('/scan/confirm')
def scan_confirm():
    try:
        token = request.args.get('token')
        if not token:
            return "无效的登录请求"
        
        scan_token = ScanToken.query.filter(
            ScanToken.token == token,
            ScanToken.expires_at > datetime.utcnow(),
            ScanToken.used == False
        ).first()
    
        if not scan_token:
            return """
            <!DOCTYPE html>
            <html>
            <head>
                <title>登录失败</title>
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <style>
                    body { font-family: Arial, sans-serif; text-align: center; padding: 50px; }
                    h1 { color: #e74c3c; }
                    .btn { padding: 15px 30px; background: #4a90e2; color: white; border: none; border-radius: 8px; cursor: pointer; }
                </style>
            </head>
            <body>
                <h1>登录失败</h1>
                <p>二维码已过期或已使用，请重新扫描</p>
                <button class="btn" onclick="closePage()">关闭</button>
                <script>
                    function closePage() {
                        if (typeof WeixinJSBridge !== 'undefined') {
                            WeixinJSBridge.call('closeWindow');
                        } else {
                            alert('请手动关闭此页面');
                        }
                    }
                </script>
            </body>
            </html>
            """
        
        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <title>登录确认</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                body {{ font-family: Arial, sans-serif; text-align: center; padding: 50px; }}
                h1 {{ color: #4a90e2; }}
                .btn {{ padding: 15px 30px; background: #4a90e2; color: white; border: none; border-radius: 8px; cursor: pointer; margin: 10px; }}
                .btn-cancel {{ background: #999; }}
                .success {{ color: #27ae60; display: none; }}
            </style>
        </head>
        <body>
            <h1>待办清单系统</h1>
            <p>确认登录到待办清单系统？</p>
            <button class="btn" onclick="confirmLogin('{token}')">确认登录</button>
            <button class="btn btn-cancel" onclick="closePage()">取消</button>
            <div id="success" class="success">
                <p>登录成功！正在关闭页面...</p>
            </div>
            <script>
                function confirmLogin(token) {{
                    document.getElementById('success').style.display = 'block';
                    fetch('/scan/confirm_login', {{
                        method: 'POST',
                        headers: {{ 'Content-Type': 'application/json' }},
                        body: JSON.stringify({{ token: token }})
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        if (data.success) {{
                            setTimeout(closePage, 1000);
                        }} else {{
                            alert('登录失败，请重试');
                        }}
                    }});
                }}
                function closePage() {{
                    if (typeof WeixinJSBridge !== 'undefined') {{
                        WeixinJSBridge.call('closeWindow');
                    }} else {{
                        alert('请手动关闭此页面');
                    }}
                }}
            </script>
        </body>
        </html>
        """
    except Exception as e:
        db.session.rollback()
        return "无效的登录请求"

@app.route('/scan/confirm_login', methods=['POST'])
def confirm_login():
    try:
        token = request.json.get('token')
        if not token:
            return jsonify({'success': False, 'error': '缺少 token'})
        
        scan_token = ScanToken.query.filter(
            ScanToken.token == token,
            ScanToken.expires_at > datetime.utcnow(),
            ScanToken.used == False
        ).first()
        
        if not scan_token:
            return jsonify({'success': False, 'error': '无效的 token'})
        
        scan_token.used = True
        db.session.commit()
        
        username = f'scan_user_{token[:8]}'
        user = User.query.filter_by(username=username).first()
        
        if not user:
            user = User(username=username)
            user.set_password('scan_login')
            db.session.add(user)
            db.session.commit()
        
        user.last_login = datetime.utcnow()
        db.session.commit()
        
        session['user_id'] = user.id
        session['username'] = user.username
        
        return jsonify({'success': True, 'message': '登录成功'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': '登录失败'})

@app.route('/scan/check_status')
def check_status():
    try:
        if session.get('user_id'):
            return jsonify({'success': True, 'logged_in': True})
        
        current_time = datetime.utcnow()
        cutoff_time = current_time - timedelta(seconds=10)
        
        user = User.query.filter(
            User.username.like('scan_user_%'),
            User.last_login >= cutoff_time
        ).order_by(User.last_login.desc()).first()
        
        if user:
            session['user_id'] = user.id
            return jsonify({'success': True, 'logged_in': True})
        
        return jsonify({'success': True, 'logged_in': False})
    except Exception as e:
        return jsonify({'success': False, 'error': '检查登录状态失败'})

# ==================== 主页面路由 ====================

@app.route('/')
@app.route('/index')
def index():
    user_id = session.get('user_id')
    user = User.query.get(user_id)
    username = user.username if user else None
    real_username = username
    
    categories = Category.query.all()
    custom_categories = [cat.name for cat in categories]
    
    category = request.args.get('category', '')
    priority = request.args.get('priority', '')
    status = request.args.get('status', '')
    search = request.args.get('search', '').strip()
    sort_by = request.args.get('sort_by', 'created_at')
    parent_id = request.args.get('parent_id', '')

    # ✅ 修复：添加用户过滤
    if parent_id and parent_id.isdigit():
        query = Todo.query.filter(Todo.parent_id == int(parent_id), Todo.user_id == user_id)
    else:
        query = Todo.query.filter(Todo.parent_id == None, Todo.user_id == user_id)
    
    if category and (category in ['work', 'study', 'life'] or category in custom_categories):
        query = query.filter(Todo.category == category)
    
    if priority and priority in ['high', 'medium', 'low']:
        query = query.filter(Todo.priority == priority)
    
    if status == 'completed':
        query = query.filter(Todo.completed == True)
    elif status == 'uncompleted':
        query = query.filter(Todo.completed == False)
    
    if search:
        query = query.filter(
            (Todo.content.like(f'%{search}%')) | 
            ((Todo.note != None) & Todo.note.like(f'%{search}%'))
        )

    if sort_by == 'priority':
        priority_order = db.case(
            [(Todo.priority == 'high', 0), (Todo.priority == 'medium', 1), (Todo.priority == 'low', 2)],
            else_=3
        )
        query = query.order_by(priority_order, Todo.created_at.desc())
    elif sort_by == 'deadline':
        query = query.order_by(Todo.deadline.asc(), Todo.created_at.desc())
    elif sort_by == 'sort_order':
        query = query.order_by(Todo.sort_order.asc(), Todo.created_at.desc())
    elif sort_by == 'updated_at':
        query = query.order_by(Todo.updated_at.desc())
    else:
        query = query.order_by(Todo.created_at.desc())
    
    todos = query.all()
    
    # 统计数据（只统计当前用户）
    total = Todo.query.filter(Todo.parent_id == None, Todo.user_id == user_id).count()
    completed = Todo.query.filter(Todo.completed == True, Todo.parent_id == None, Todo.user_id == user_id).count()
    completed_rate = (completed / total * 100) if total > 0 else 0
    
    category_stats = {
        'work': Todo.query.filter(Todo.category == 'work', Todo.parent_id == None, Todo.user_id == user_id).count(),
        'study': Todo.query.filter(Todo.category == 'study', Todo.parent_id == None, Todo.user_id == user_id).count(),
        'life': Todo.query.filter(Todo.category == 'life', Todo.parent_id == None, Todo.user_id == user_id).count()
    }
    for cat in categories:
        category_stats[cat.name] = Todo.query.filter(Todo.category == cat.name, Todo.parent_id == None, Todo.user_id == user_id).count()

    reminders = []
    for todo in todos:
        if todo.is_expired:
            reminders.append(f"⚠️ 待办「{todo.content}」已过期！")
        elif todo.is_near_deadline:
            reminders.append(f"⏰ 待办「{todo.content}」即将截止（{todo.deadline}）！")

    trend_data = []
    for i in range(7):
        day = date.today() - timedelta(days=6-i)
        count = Todo.query.filter(
            Todo.completed == True,
            db.func.date(Todo.completed_at) == day,
            Todo.parent_id == None,
            Todo.user_id == user_id
        ).count()
        trend_data.append({'date': day.strftime('%m-%d'), 'count': count})
        
    priority_stats = {
        'high': Todo.query.filter(Todo.priority == 'high', Todo.parent_id == None, Todo.user_id == user_id).count(),
        'medium': Todo.query.filter(Todo.priority == 'medium', Todo.parent_id == None, Todo.user_id == user_id).count(),
        'low': Todo.query.filter(Todo.priority == 'low', Todo.parent_id == None, Todo.user_id == user_id).count()
    }

    return render_template(
        'index.html',
        todos=todos,
        categories=categories,
        custom_categories=custom_categories,
        current_category=category,
        current_priority=priority,
        current_status=status,
        current_search=search,
        current_sort=sort_by,
        current_parent=parent_id,
        completed_rate=round(completed_rate, 1),
        category_stats=category_stats,
        priority_stats=priority_stats,
        total_todos=total,
        completed_todos=completed,
        reminders=reminders,
        trend_data=trend_data,
        today=date.today().isoformat(),
        username=username,
        real_username=real_username
    )

# ==================== 统计页面 ====================

@app.route('/statistics')
@login_required
def statistics():
    user_id = session.get('user_id')
    user = User.query.get(user_id)
    username = user.username if user else None
    real_username = username
    
    total_todos = 0
    completed_todos = 0
    pending_todos = 0
    completed_rate = 0
    category_stats = {}
    priority_stats = {}
    categories = []
    trend_data = []
    
    if user_id:
        todos = Todo.query.filter_by(user_id=user_id).all()
        total_todos = len(todos)
        completed_todos = len([todo for todo in todos if todo.completed])
        pending_todos = total_todos - completed_todos
        completed_rate = round((completed_todos / total_todos * 100), 1) if total_todos > 0 else 0
        
        for todo in todos:
            category = todo.category
            category_stats[category] = category_stats.get(category, 0) + 1
        
        for todo in todos:
            priority = todo.priority
            priority_stats[priority] = priority_stats.get(priority, 0) + 1
        
        categories = Category.query.all()
        
        # 生成当前年份的12个月数据
        current_year = datetime.now().year
        trend_data = []
        
        for month in range(1, 13):
            # 计算每个月的开始和结束日期
            month_start = datetime(current_year, month, 1)
            if month == 12:
                month_end = datetime(current_year + 1, 1, 1) - timedelta(days=1)
            else:
                month_end = datetime(current_year, month + 1, 1) - timedelta(days=1)
            
            # 统计该月完成的任务数
            month_completed = Todo.query.filter(
                Todo.user_id == user_id,
                Todo.completed == True,
                Todo.completed_at >= month_start,
                Todo.completed_at <= month_end
            ).count()
            trend_data.append(month_completed)
        
        # 计算按时完成率
        on_time_count = 0
        overdue_count = 0
        for todo in todos:
            if todo.completed and todo.deadline and todo.completed_at:
                if todo.completed_at.date() <= todo.deadline:
                    on_time_count += 1
                else:
                    overdue_count += 1
        
        # 计算每日完成任务数（最近7天）
        daily_completed = [0] * 7
        weekdays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
        for i in range(7):
            target_date = date.today() - timedelta(days=6 - i)
            day_completed = Todo.query.filter(
                Todo.user_id == user_id,
                Todo.completed == True,
                db.func.date(Todo.completed_at) == target_date
            ).count()
            daily_completed[i] = day_completed
    
    return render_template('statistics.html', 
                          username=username,
                          real_username=real_username,
                          total_todos=total_todos,
                          completed_todos=completed_todos,
                          pending_todos=pending_todos,
                          completed_rate=completed_rate,
                          category_stats=category_stats,
                          priority_stats=priority_stats,
                          categories=categories,
                          trend_data=trend_data,
                          on_time_count=on_time_count,
                          overdue_count=overdue_count,
                          daily_completed=daily_completed)

# ==================== 设置/个人资料页面 ====================

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    user_id = session.get('user_id')
    user = User.query.get(user_id)
    username = user.username if user else None
    real_username = username
    
    # 获取或创建用户设置
    user_setting = UserSetting.query.filter_by(user_id=user_id).first()
    if not user_setting:
        user_setting = UserSetting(user_id=user_id)
        db.session.add(user_setting)
        db.session.commit()
    
    if request.method == 'POST':
        # 保存设置
        theme = request.form.get('theme', 'light')
        theme_color = request.form.get('theme_color', '#66b2ff')
        reminder_enabled = request.form.get('reminder_enabled') == 'true'
        notification_enabled = request.form.get('notification_enabled') == 'true'
        
        user_setting.theme = theme
        user_setting.theme_color = theme_color
        user_setting.reminder_enabled = reminder_enabled
        user_setting.notification_enabled = notification_enabled
        db.session.commit()
        
        return jsonify({'success': True, 'message': '设置保存成功'})
    
    return render_template('settings.html', 
                          username=username, 
                          real_username=real_username,
                          user_setting=user_setting)

@app.route('/profile')
@login_required
def profile():
    user_id = session.get('user_id')
    user = User.query.get(user_id)
    username = user.username if user else None
    real_username = username
    
    total_todos = 0
    completed_todos = 0
    
    if user_id:
        total_todos = Todo.query.filter_by(user_id=user_id).count()
        completed_todos = Todo.query.filter_by(user_id=user_id, completed=True).count()
    
    return render_template('profile.html', 
                          username=username,
                          real_username=real_username,
                          user=user,
                          total_todos=total_todos,
                          completed_todos=completed_todos)
@app.route('/upload_avatar', methods=['POST'])
@login_required
def upload_avatar():
    try:
        user_id = session.get('user_id')
        user = User.query.get(user_id)
        
        if 'avatar' in request.files:
            file = request.files['avatar']
            if file and file.filename != '':
                # 生成唯一文件名
                import uuid
                ext = file.filename.rsplit('.', 1)[1].lower()
                filename = f"{uuid.uuid4()}.{ext}"
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(filepath)
                
                # 删除旧头像
                if user.avatar:
                    old_filepath = os.path.join(app.config['UPLOAD_FOLDER'], user.avatar)
                    if os.path.exists(old_filepath):
                        os.remove(old_filepath)
                
                # 更新用户头像
                user.avatar = filename
                db.session.commit()
                
                return jsonify({'success': True, 'avatar': filename})
        
        return jsonify({'success': False, 'error': '请选择文件'}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500
@app.route('/change_password', methods=['POST'])
@login_required
def change_password():
    try:
        user_id = session.get('user_id')
        user = User.query.get(user_id)
        
        old_password = request.json.get('old_password')
        new_password = request.json.get('new_password')
        confirm_password = request.json.get('confirm_password')
        
        if not old_password or not new_password or not confirm_password:
            return jsonify({'success': False, 'error': '请填写所有字段'}), 400
        
        if not user.check_password(old_password):
            return jsonify({'success': False, 'error': '原密码错误'}), 400
        
        if new_password != confirm_password:
            return jsonify({'success': False, 'error': '两次输入的密码不一致'}), 400
        
        if len(new_password) < 6:
            return jsonify({'success': False, 'error': '密码长度至少6位'}), 400
        
        user.set_password(new_password)
        db.session.commit()
        
        return jsonify({'success': True, 'message': '密码修改成功'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500
# ==================== 待办 CRUD 操作 ====================

@app.route('/add', methods=['POST'])
@login_required
def add_todo():
    try:
        user_id = session.get('user_id')
        content = request.form.get('content', '').strip()
        note = request.form.get('note', '').strip()
        category = request.form.get('category', 'life')
        priority = request.form.get('priority', 'medium')
        deadline_str = request.form.get('deadline', '')
        repeat_type = request.form.get('repeat_type', 'none')
        parent_id = request.form.get('parent_id', '')
        parent_id = int(parent_id) if parent_id and parent_id.isdigit() else None

        if not content:
            return jsonify({'success': False, 'error': '待办内容不能为空'}), 400
        
        deadline = None
        if deadline_str:
            try:
                deadline = datetime.strptime(deadline_str, '%Y-%m-%d').date()
            except:
                return jsonify({'success': False, 'error': '截止时间格式错误'}), 400

        attachment = None
        if 'attachment' in request.files:
            file = request.files['attachment']
            if file and file.filename != '':
                filename = secure_filename(file.filename)
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(filepath)
                attachment = filename  # ✅ 只存储文件名

        max_order = db.session.query(db.func.max(Todo.sort_order)).scalar() or 0

        new_todo = Todo(
            content=content,
            note=note,
            category=category,
            priority=priority,
            deadline=deadline,
            sort_order=max_order + 1,
            repeat_type=repeat_type,
            parent_id=parent_id,
            attachment=attachment,
            user_id=user_id
        )
        db.session.add(new_todo)
        db.session.commit()

        return jsonify({'success': True, 'id': new_todo.id, 'content': new_todo.content})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/edit', methods=['POST'])
@login_required
def edit_todo():
    try:
        user_id = session.get('user_id')
        id = request.form.get('id')
        if not id:
            return jsonify({'success': False, 'error': '缺少 ID 参数'}), 400
        
        todo = Todo.query.get_or_404(id)
        # ✅ 验证用户权限
        if todo.user_id != user_id:
            return jsonify({'success': False, 'error': '无权限操作'}), 403
        
        content = request.form.get('content', '').strip()
        note = request.form.get('note', '').strip()
        category = request.form.get('category', 'life')
        priority = request.form.get('priority', 'medium')
        deadline_str = request.form.get('deadline', '')
        repeat_type = request.form.get('repeat_type', 'none')

        if not content:
            return jsonify({'success': False, 'error': '待办内容不能为空'}), 400
        
        todo.content = content
        todo.note = note
        todo.category = category
        todo.priority = priority
        todo.repeat_type = repeat_type
        
        if deadline_str:
            todo.deadline = datetime.strptime(deadline_str, '%Y-%m-%d').date()
        else:
            todo.deadline = None

        if 'attachment' in request.files:
            file = request.files['attachment']
            if file and file.filename != '':
                if todo.attachment:
                    filepath = os.path.join(app.config['UPLOAD_FOLDER'], todo.attachment)
                    if os.path.exists(filepath):
                        os.remove(filepath)
                filename = secure_filename(file.filename)
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(filepath)
                todo.attachment = filename

        db.session.commit()
        return jsonify({'success': True, 'content': todo.content})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/toggle', methods=['POST'])
@login_required
def toggle_todo():
    try:
        user_id = session.get('user_id')
        data = request.json
        id = data.get('id')
        completed = data.get('completed')
        
        if id is None:
            return jsonify({'success': False, 'error': '缺少 ID 参数'}), 400
        
        todo = Todo.query.get_or_404(id)
        # ✅ 验证用户权限
        if todo.user_id != user_id:
            return jsonify({'success': False, 'error': '无权限操作'}), 403
        
        todo.completed = completed
        
        if todo.completed:
            todo.completed_at = datetime.now()
            
            if todo.repeat_type != 'none':
                new_deadline = None
                if todo.deadline:
                    if todo.repeat_type == 'daily':
                        new_deadline = todo.deadline + timedelta(days=1)
                    elif todo.repeat_type == 'weekly':
                        new_deadline = todo.deadline + timedelta(weeks=1)
                    elif todo.repeat_type == 'monthly':
                        new_deadline = todo.deadline + timedelta(days=30)
                
                max_order = db.session.query(db.func.max(Todo.sort_order)).scalar() or 0
                
                new_todo = Todo(
                    content=todo.content,
                    note=todo.note,
                    category=todo.category,
                    priority=todo.priority,
                    deadline=new_deadline,
                    sort_order=max_order + 1,
                    repeat_type=todo.repeat_type,
                    parent_id=todo.parent_id,
                    attachment=todo.attachment,
                    user_id=user_id
                )
                db.session.add(new_todo)
        else:
            todo.completed_at = None

        db.session.commit()
        return jsonify({'success': True, 'message': '操作成功'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/delete', methods=['POST'])
@login_required
def delete_todo():
    try:
        user_id = session.get('user_id')
        id = request.json.get('id')
        if not id:
            return jsonify({'success': False, 'error': '缺少 ID 参数'}), 400
        
        todo = Todo.query.get_or_404(id)
        # ✅ 验证用户权限
        if todo.user_id != user_id:
            return jsonify({'success': False, 'error': '无权限操作'}), 403
        
        # 删除附件
        if todo.attachment:
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], todo.attachment)
            if os.path.exists(filepath):
                os.remove(filepath)
        
        # 删除子任务
        children = Todo.query.filter(Todo.parent_id == id).all()
        for child in children:
            if child.attachment:
                child_filepath = os.path.join(app.config['UPLOAD_FOLDER'], child.attachment)
                if os.path.exists(child_filepath):
                    os.remove(child_filepath)
            db.session.delete(child)
        
        db.session.delete(todo)
        db.session.commit()
        return jsonify({'success': True, 'message': '删除成功'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/delete_completed', methods=['POST'])
@login_required
def delete_completed():
    try:
        user_id = session.get('user_id')
        completed_todos = Todo.query.filter(
            Todo.completed == True, 
            Todo.parent_id == None,
            Todo.user_id == user_id
        ).all()
        count = len(completed_todos)
        
        for todo in completed_todos:
            if todo.attachment:
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], todo.attachment)
                if os.path.exists(filepath):
                    os.remove(filepath)
            
            children = Todo.query.filter(Todo.parent_id == todo.id).all()
            for child in children:
                if child.attachment:
                    child_filepath = os.path.join(app.config['UPLOAD_FOLDER'], child.attachment)
                    if os.path.exists(child_filepath):
                        os.remove(child_filepath)
                db.session.delete(child)
            
            db.session.delete(todo)
        
        db.session.commit()
        return jsonify({'success': True, 'count': count})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/batch_operate', methods=['POST'])
@login_required
def batch_operate():
    try:
        user_id = session.get('user_id')
        todo_ids = request.json.get('ids', [])
        operation = request.json.get('operation', '')
        value = request.json.get('value', '')

        if not todo_ids or not operation:
            return jsonify({'success': False, 'error': '参数不完整'}), 400

        todos = Todo.query.filter(Todo.id.in_(todo_ids), Todo.user_id == user_id).all()
        
        for todo in todos:
            if operation == 'delete':
                if todo.attachment:
                    filepath = os.path.join(app.config['UPLOAD_FOLDER'], todo.attachment)
                    if os.path.exists(filepath):
                        os.remove(filepath)
                
                children = Todo.query.filter(Todo.parent_id == todo.id).all()
                for child in children:
                    if child.attachment:
                        child_filepath = os.path.join(app.config['UPLOAD_FOLDER'], child.attachment)
                        if os.path.exists(child_filepath):
                            os.remove(child_filepath)
                    db.session.delete(child)
                
                db.session.delete(todo)
            else:
                if operation == 'complete':
                    todo.completed = True
                    todo.completed_at = datetime.now()
                elif operation == 'uncomplete':
                    todo.completed = False
                    todo.completed_at = None
                elif operation == 'category':
                    todo.category = value
                elif operation == 'priority':
                    todo.priority = value
                elif operation == 'repeat_type':
                    todo.repeat_type = value

        db.session.commit()
        return jsonify({'success': True, 'count': len(todos)})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/update_sort', methods=['POST'])
@login_required
def update_sort():
    try:
        user_id = session.get('user_id')
        sort_data = request.json.get('sortData', [])
        
        for item in sort_data:
            todo = Todo.query.filter_by(id=item['id'], user_id=user_id).first()
            if todo:
                todo.sort_order = item['order']
        
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

# ==================== 导出功能 ====================

@app.route('/export_data/<format_type>')
@app.route('/export')
@login_required
def export_data(format_type=None):
    if format_type is None:
        format_type = request.args.get('format', 'json')
    
    try:
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'error': '用户未登录'}), 401
        
        user = User.query.filter_by(id=user_id).first()
        if not user:
            return jsonify({'success': False, 'error': '用户不存在'}), 404
        
        todos = Todo.query.filter(
            Todo.parent_id == None,
            Todo.user_id == user_id
        ).all()
        
        data = [todo.to_dict() for todo in todos]
        
        if format_type == 'json':
            return jsonify({
                'success': True,
                'data': data,
                'export_time': datetime.now().isoformat()
            })
        elif format_type == 'csv':
            output = io.StringIO()
            default_fieldnames = [
                'id', 'content', 'note', 'category', 'priority', 'deadline',
                'sort_order', 'completed', 'completed_at', 'created_at',
                'updated_at', 'repeat_type', 'parent_id', 'attachment', 'user_id'
            ]
            fieldnames = list(next(iter(data), {}).keys()) if data else default_fieldnames
            writer = csv.DictWriter(output, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(data)
            output.seek(0)
            
            return app.response_class(
                output,
                mimetype="text/csv",
                headers={"Content-Disposition": f"attachment;filename=todo_export_{datetime.now().strftime('%Y%m%d')}.csv"}
            )
        else:
            return jsonify({'success': False, 'error': '不支持的导出格式'}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# ==================== 分类管理 ====================

@app.route('/category/<action>', methods=['POST'])
@login_required
def manage_category(action):
    try:
        name = request.form.get('name', '').strip()
        icon = request.form.get('icon', 'bi-tag')
        color = request.form.get('color', '#f87aa7')
        
        if action == 'add':
            if not name:
                return jsonify({'success': False, 'error': '分类名称不能为空'}), 400
            if Category.query.filter_by(name=name).first():
                return jsonify({'success': False, 'error': '分类已存在'}), 400
            
            new_category = Category(name=name, icon=icon, color=color)
            db.session.add(new_category)
            db.session.commit()
            
        elif action == 'edit':
            cat_id = request.form.get('id', '')
            if not cat_id or not name:
                return jsonify({'success': False, 'error': '参数不完整'}), 400
            
            category = Category.query.get_or_404(cat_id)
            category.name = name
            category.icon = icon
            category.color = color
            db.session.commit()
            
            Todo.query.filter_by(category=request.form.get('old_name', '')).update({
                'category': name
            })
            db.session.commit()
            
        elif action == 'delete':
            cat_id = request.form.get('id', '')
            if not cat_id:
                return jsonify({'success': False, 'error': '参数不完整'}), 400
            
            category = Category.query.get_or_404(cat_id)
            Todo.query.filter_by(category=category.name).update({
                'category': 'life'
            })
            db.session.delete(category)
            db.session.commit()
        
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

# ==================== 日历功能 ====================

@app.route('/calendar')
@login_required
def calendar():
    user_id = session.get('user_id')
    user = User.query.get(user_id)
    real_username = user.username if user else None
    
    # ✅ 修复：添加用户过滤
    todos = Todo.query.filter(
        Todo.user_id == user_id,
        Todo.parent_id == None
    ).all()
    
    calendar_data = {}
    for todo in todos:
        if todo.completed_at:
            date_str = todo.completed_at.date().isoformat()
        elif todo.deadline:
            date_str = todo.deadline.isoformat()
        else:
            continue
        
        if date_str not in calendar_data:
            calendar_data[date_str] = {
                'total': 0, 
                'completed': 0, 
                'uncompleted': 0,
                'todos': []
            }
        
        calendar_data[date_str]['total'] += 1
        if todo.completed:
            calendar_data[date_str]['completed'] += 1
        else:
            calendar_data[date_str]['uncompleted'] += 1
        
        calendar_data[date_str]['todos'].append({
            'id': todo.id,
            'content': todo.content,
            'completed': todo.completed,
            'priority': todo.priority,
            'category': todo.category
        })
    
    return render_template('calendar.html', calendar_data=calendar_data, real_username=real_username)

# ==================== 登录/注册/退出 ====================

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        user = User.query.filter_by(username=username).first()

        if user is None:
            error = '用户名不存在'
        elif not user.check_password(password):
            error = '密码错误'
        else:
            session['user_id'] = user.id
            session['username'] = user.username
            
            login_record = LoginRecord(
                user_id=user.id,
                ip_address=request.remote_addr,
                user_agent=request.user_agent.string
            )
            db.session.add(login_record)
            user.last_login = datetime.utcnow()
            db.session.commit()
            return redirect(url_for('index'))
    
    return render_template('login.html', error=error)

@app.route('/register', methods=['GET', 'POST'])
def register():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        if not username or not password:
            error = '用户名和密码不能为空'
        elif len(username) < 3:
            error = '用户名至少需要 3 个字符'
        elif len(password) < 6:
            error = '密码至少需要 6 个字符'
        elif User.query.filter_by(username=username).first():
            error = '用户名已被注册'
        else:
            new_user = User(username=username)
            new_user.set_password(password)
            db.session.add(new_user)
            db.session.commit()
            return redirect(url_for('login'))
    
    return render_template('register.html', error=error)

@app.route('/delete_account', methods=['POST'])
@login_required
def delete_account():
    try:
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'error': '用户未登录'}), 401
        
        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'error': '用户不存在'}), 404
        
        todos = Todo.query.filter_by(user_id=user_id).all()
        for todo in todos:
            if todo.attachment:
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], todo.attachment)
                if os.path.exists(filepath):
                    os.remove(filepath)
            db.session.delete(todo)
        
        db.session.delete(user)
        db.session.commit()
        
        session.pop('user_id', None)
        session.pop('username', None)
        
        return jsonify({'success': True, 'message': '账号已成功注销'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    session.pop('username', None)
    return redirect(url_for('login'))
# ==================== 忘记密码相关路由 ====================
@app.route('/forgot_password', methods=['GET'])
def forgot_password():
    return render_template('forgot_password.html')
@app.route('/reset_password', methods=['POST'])
def reset_password():
    try:
        phone = request.json.get('phone')
        code = request.json.get('code')
        new_password = request.json.get('new_password')
        confirm_password = request.json.get('confirm_password')
        
        if not all([phone, code, new_password, confirm_password]):
            return jsonify({'success': False, 'error': '请填写所有字段'})
        
        if new_password != confirm_password:
            return jsonify({'success': False, 'error': '两次输入的密码不一致'})
        
        if len(new_password) < 6:
            return jsonify({'success': False, 'error': '密码长度至少 6 位'})
        
        # 验证验证码
        verification_code = VerificationCode.query.filter(
            VerificationCode.phone == phone,
            VerificationCode.code == code,
            VerificationCode.expires_at > datetime.utcnow(),
            VerificationCode.used == False
        ).first()
        
        if not verification_code:
            return jsonify({'success': False, 'error': '验证码错误或已过期'})
        
        # 查找用户（先通过手机号查找，再通过用户名查找）
        user = User.query.filter_by(phone=phone).first()
        if not user:
            user = User.query.filter_by(username=phone).first()
        if not user:
            return jsonify({'success': False, 'error': '用户不存在'})
        
        # 标记验证码为已使用
        verification_code.used = True
        db.session.commit()
        
        # 更新用户密码
        user.set_password(new_password)
        db.session.commit()
        
        return jsonify({'success': True, 'message': '密码重置成功'})
    except Exception as e:
        db.session.rollback()
        print(f"重置密码失败：{str(e)}")
        return jsonify({'success': False, 'error': '重置密码失败'})
# ==================== 其他页面 ====================

@app.route('/about')
def about():
    user_id = session.get('user_id')
    username = session.get('username')
    real_username = username
    if user_id:
        user = User.query.get(user_id)
        if user:
            real_username = user.username
    return render_template('about.html', username=username, real_username=real_username)

@app.route('/report')
@login_required
def report():
    user_id = session.get('user_id')
    username = session.get('username')
    real_username = username
    if user_id:
        user = User.query.get(user_id)
        if user:
            real_username = user.username
    return render_template('report.html', username=username, real_username=real_username)

# 修复API路由
@app.route('/api/generate_report', methods=['GET'])  # 确保路由与前端调用匹配
@login_required
def get_annual_report():
    try:
        user_id = session['user_id']
        current_year = datetime.utcnow().year
        start_date = datetime(current_year, 1, 1)
        end_date = datetime(current_year, 12, 31, 23, 59, 59)
        
        # 1. 登录天数统计 - 确保每次登录都记录并正确统计
        login_days = db.session.query(
            func.count(func.distinct(func.date(LoginRecord.login_time)))
        ).filter(
            LoginRecord.user_id == user_id
        ).scalar() or 0
         # 2. 任务完成情况 - 统计所有任务，包括当年和之前的
        total_todos = Todo.query.filter(
            Todo.user_id == user_id
        ).count()
        
        completed_todos = Todo.query.filter(
            Todo.user_id == user_id,
            Todo.completed == True
        ).count()
        
        # 3. 任务分类情况 - 统计所有任务的分类
        category_stats = db.session.query(
            Todo.category,
            func.count(Todo.id).label('count')
        ).filter(
            Todo.user_id == user_id
        ).group_by(Todo.category).all()
        
        category_data = {cat: count for cat, count in category_stats}
        
        # 4. 时间管理相关统计
        # 按时完成的任务
        on_time_todos = Todo.query.filter(
            Todo.user_id == user_id,
            Todo.completed == True,
            Todo.completed_at <= Todo.deadline,
            Todo.deadline != None
        ).count()
        
        # 逾期任务
        overdue_todos = Todo.query.filter(
            Todo.user_id == user_id,
            Todo.completed == False,
            Todo.deadline < date.today(),
            Todo.deadline != None
        ).count()
        
        # 每日完成情况
        daily_completion = db.session.query(
            func.date(Todo.completed_at).label('date'),
            func.count(Todo.id).label('count')
        ).filter(
            Todo.user_id == user_id,
            Todo.completed == True
        ).group_by(func.date(Todo.completed_at)).all()
        
        daily_data = {str(date): count for date, count in daily_completion}

        # 最忙的一天
        busiest_day = None
        max_completions = 0
        for date_str, count in daily_data.items():
            if count > max_completions:
                max_completions = count
                busiest_day = date_str
        
        # 月度完成情况
        monthly_completion = db.session.query(
            func.strftime('%Y-%m', Todo.completed_at).label('month'),
            func.count(Todo.id).label('count')
        ).filter(
            Todo.user_id == user_id,
            Todo.completed == True
        ).group_by(func.strftime('%Y-%m', Todo.completed_at)).all()
        
        monthly_data = {month: count for month, count in monthly_completion}
        
        # 5. 任务紧急程度 - 统计所有任务的优先级
        priority_stats = db.session.query(
            Todo.priority,
            func.count(Todo.id).label('count')
        ).filter(
            Todo.user_id == user_id
        ).group_by(Todo.priority).all()
        
        priority_data = {prio: count for prio, count in priority_stats}

        # 计算完成率
        completion_rate = round((completed_todos / total_todos * 100) if total_todos > 0 else 0, 2)
        
        # 鼓励信息
        
        encouragement_messages = [
            "你是真正的任务大师！",
            "坚持就是胜利，继续加油！",
            "每一个完成的任务都是成长的阶梯。",
            "你的效率令人惊叹！",
            "新的一年，继续保持这种势头！",
            "你是时间管理的专家！",
            "每一个小目标的完成，都是向大目标迈进的一步。",
            "你的坚持和努力值得赞赏！"
        ]
        
        encouragement = random.choice(encouragement_messages)

        # 生成年度报告数据
        report_data = {
            'year': current_year,
            'login_days': login_days,
            'total_todos': total_todos,
            'completed_todos': completed_todos,
            'pending_todos': total_todos - completed_todos,  # 未完成任务数
            'completion_rate': completion_rate,
            'category_data': category_data,
            'on_time_todos': on_time_todos,
            'overdue_todos': overdue_todos,
            'daily_data': daily_data,
            'busiest_day': busiest_day,
            'max_completions': max_completions,
            'monthly_data': monthly_data,
            'priority_data': priority_data,
            'encouragement': encouragement
        }
        
        return jsonify({'success': True, 'data': report_data})
    except Exception as e:
        print(f"生成年度报告失败：{str(e)}")
        return jsonify({'success': False, 'error': '生成年度报告失败'})

# ==================== 启动服务器 ====================

if __name__ == '__main__':
    try:
        with app.app_context():
            db.create_all()
            print("✅ 数据库表已创建")
    except Exception as e:
        print("❌ 创建数据库失败:", str(e))
        raise
    
    try:
        from waitress import serve
        print("待办清单 Pro 已启动（商用级服务器）！")
        print("本地访问：http://127.0.0.1:8080")
        print("局域网访问：http://[你的本机 IP]:8080")
        serve(app, host='0.0.0.0', port=8080, threads=8)
        
        import webbrowser
        webbrowser.open('http://localhost:8080')
    except ImportError:
        print("未安装 Waitress，使用 Flask 内置开发服务器启动...")
        app.run(debug=True, host='0.0.0.0', port=8080)
        
        import webbrowser
        webbrowser.open('http://localhost:8080')
