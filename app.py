
import os
from datetime import datetime

from flask import Flask, render_template, request, redirect, url_for, jsonify, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user,
    login_required, logout_user, current_user
)
from flask_socketio import SocketIO, join_room, emit
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "development-secret-change-before-deployment"
)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///taskflow.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
socketio = SocketIO(app, cors_allowed_origins=[])

login_manager = LoginManager(app)
login_manager.login_view = "login"


# ---------------- DATABASE MODELS ----------------

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)


class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"))


class Membership(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("project.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(30), default="To Do")
    project_id = db.Column(db.Integer, db.ForeignKey("project.id"))
    assigned_to = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey("task.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    message = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# ---------------- HELPER FUNCTIONS ----------------

def is_member(project_id):
    return Membership.query.filter_by(
        project_id=project_id,
        user_id=current_user.id
    ).first() is not None


def can_manage(project):
    return project.owner_id == current_user.id


def notify(user_id, message):
    notification = Notification(
        user_id=user_id,
        message=message
    )
    db.session.add(notification)
    db.session.flush()

    socketio.emit(
        "notification",
        {"message": message, "id": notification.id},
        to=f"user_{user_id}"
    )


def project_update(project_id, message):
    socketio.emit(
        "project-update",
        {"message": message},
        to=f"project_{project_id}"
    )


# ---------------- AUTHENTICATION ----------------

@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or len(password) < 8:
            flash("Enter a username and a password of at least 8 characters.")
            return redirect(url_for("register"))

        if User.query.filter_by(username=username).first():
            flash("Username already exists.")
            return redirect(url_for("register"))

        user = User(
            username=username,
            password=generate_password_hash(password)
        )

        db.session.add(user)
        db.session.commit()

        flash("Account created successfully. Please login.")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = User.query.filter_by(username=username).first()

        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for("dashboard"))

        flash("Invalid username or password.")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# ---------------- DASHBOARD ----------------

@app.route("/dashboard")
@login_required
def dashboard():
    projects = Project.query.join(
        Membership,
        Membership.project_id == Project.id
    ).filter(
        Membership.user_id == current_user.id
    ).all()

    return render_template(
        "dashboard.html",
        username=current_user.username,
        projects=projects
    )


# ---------------- PROJECT MANAGEMENT ----------------

@app.route("/api/projects", methods=["POST"])
@login_required
def create_project():
    data = request.get_json() or {}

    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()

    if not name or len(name) > 150:
        return jsonify({"error": "Enter a valid project name"}), 400

    project = Project(
        name=name,
        description=description,
        owner_id=current_user.id
    )

    db.session.add(project)
    db.session.flush()

    membership = Membership(
        project_id=project.id,
        user_id=current_user.id
    )

    db.session.add(membership)
    db.session.commit()

    return jsonify({
        "message": "Project created",
        "id": project.id
    })


@app.route("/api/projects/<int:project_id>/members", methods=["POST"])
@login_required
def add_member(project_id):
    project = db.session.get(Project, project_id)

    if not project or not is_member(project_id):
        return jsonify({"error": "Project not found"}), 404

    if not can_manage(project):
        return jsonify({"error": "Only the project owner can add members"}), 403

    data = request.get_json() or {}
    username = str(data.get("username", "")).strip()

    user = User.query.filter_by(username=username).first()

    if not user:
        return jsonify({"error": "User not found"}), 404

    if is_member_for_user(project_id, user.id):
        return jsonify({"error": "User already belongs to project"}), 400

    db.session.add(Membership(
        project_id=project_id,
        user_id=user.id
    ))

    notify(user.id, f"You were added to project: {project.name}")
    db.session.commit()

    project_update(project_id, "A new member joined the project")

    return jsonify({"message": "Member added successfully"})


def is_member_for_user(project_id, user_id):
    return Membership.query.filter_by(
        project_id=project_id,
        user_id=user_id
    ).first() is not None


@app.route("/api/projects/<int:project_id>/members")
@login_required
def get_members(project_id):
    if not is_member(project_id):
        return jsonify({"error": "Access denied"}), 403

    memberships = Membership.query.filter_by(
        project_id=project_id
    ).all()

    users = [
        db.session.get(User, member.user_id)
        for member in memberships
    ]

    return jsonify([
        {"id": user.id, "username": user.username}
        for user in users if user
    ])


# ---------------- TASK MANAGEMENT ----------------

@app.route("/api/projects/<int:project_id>/tasks", methods=["GET", "POST"])
@login_required
def tasks(project_id):
    project = db.session.get(Project, project_id)

    if not project or not is_member(project_id):
        return jsonify({"error": "Access denied"}), 403

    if request.method == "POST":
        data = request.get_json() or {}

        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()
        assigned_to = data.get("assigned_to")

        if not title or len(title) > 200:
            return jsonify({"error": "Enter a valid task title"}), 400

        if assigned_to in ("", None):
            assigned_to = None
        else:
            try:
                assigned_to = int(assigned_to)
            except (ValueError, TypeError):
                return jsonify({"error": "Invalid assignee"}), 400

            if not is_member_for_user(project_id, assigned_to):
                return jsonify({"error": "Assignee is not a project member"}), 400

        task = Task(
            title=title,
            description=description,
            project_id=project_id,
            assigned_to=assigned_to,
            created_by=current_user.id
        )

        db.session.add(task)
        db.session.flush()

        if assigned_to and assigned_to != current_user.id:
            notify(assigned_to, f"New task assigned: {title}")

        db.session.commit()

        project_update(project_id, "A new task was created")

        return jsonify({"message": "Task created", "id": task.id})

    task_list = Task.query.filter_by(project_id=project_id).all()

    result = []

    for task in task_list:
        assignee = db.session.get(User, task.assigned_to) if task.assigned_to else None

        result.append({
            "id": task.id,
            "title": task.title,
            "description": task.description,
            "status": task.status,
            "assigned_to": task.assigned_to,
            "assignee": assignee.username if assignee else "Unassigned"
        })

    return jsonify(result)


@app.route("/api/tasks/<int:task_id>", methods=["PATCH"])
@login_required
def update_task(task_id):
    task = db.session.get(Task, task_id)

    if not task or not is_member(task.project_id):
        return jsonify({"error": "Task not found"}), 404

    data = request.get_json() or {}
    status = data.get("status")

    allowed_statuses = ["To Do", "In Progress", "Done"]

    if status not in allowed_statuses:
        return jsonify({"error": "Invalid task status"}), 400

    task.status = status
    db.session.commit()

    project_update(task.project_id, f"Task updated: {task.title}")

    return jsonify({"message": "Task updated"})


# ---------------- TASK COMMENTS ----------------

@app.route("/api/tasks/<int:task_id>/comments", methods=["GET", "POST"])
@login_required
def comments(task_id):
    task = db.session.get(Task, task_id)

    if not task or not is_member(task.project_id):
        return jsonify({"error": "Access denied"}), 403

    if request.method == "POST":
        data = request.get_json() or {}
        message = str(data.get("message", "")).strip()

        if not message or len(message) > 2000:
            return jsonify({"error": "Enter a valid comment"}), 400

        comment = Comment(
            task_id=task_id,
            user_id=current_user.id,
            message=message
        )

        db.session.add(comment)
        db.session.commit()

        project_update(task.project_id, "A task received a new comment")

        return jsonify({"message": "Comment added"})

    comment_list = Comment.query.filter_by(
        task_id=task_id
    ).order_by(Comment.created_at.asc()).all()

    result = []

    for comment in comment_list:
        user = db.session.get(User, comment.user_id)

        result.append({
            "username": user.username if user else "User",
            "message": comment.message,
            "time": comment.created_at.strftime("%d-%m-%Y %H:%M")
        })

    return jsonify(result)


# ---------------- NOTIFICATIONS ----------------

@app.route("/api/notifications")
@login_required
def notifications():
    items = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.created_at.desc()).limit(30).all()

    return jsonify([
        {
            "id": item.id,
            "message": item.message,
            "is_read": item.is_read
        }
        for item in items
    ])


@app.route("/api/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def mark_notification_read(notification_id):
    item = db.session.get(Notification, notification_id)

    if not item or item.user_id != current_user.id:
        return jsonify({"error": "Notification not found"}), 404

    item.is_read = True
    db.session.commit()

    return jsonify({"message": "Notification marked as read"})


# ---------------- SOCKET.IO REAL-TIME ----------------

@socketio.on("connect")
def socket_connect(auth=None):
    if not current_user.is_authenticated:
        return False

    join_room(f"user_{current_user.id}")


@socketio.on("join-project")
def join_project(data):
    if not current_user.is_authenticated:
        return

    try:
        project_id = int(data.get("project_id"))
    except (ValueError, TypeError, AttributeError):
        return

    if is_member(project_id):
        join_room(f"project_{project_id}")
        emit("project-update", {"message": "Connected to project"})


@socketio.on("disconnect")
def socket_disconnect():
    pass


# ---------------- START APPLICATION ----------------

with app.app_context():
    db.create_all()


if __name__ == "__main__":
    socketio.run(
        app,
        host="127.0.0.1",
        port=5000,
        debug=True
    )
