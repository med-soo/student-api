import csv
import hmac
import io
import os
import re
from datetime import date

from flask import Flask, Response, jsonify, render_template, request, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__, template_folder=os.path.dirname(os.path.abspath(__file__)))
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY") or os.urandom(32),
    ADMIN_USERNAME=os.getenv("ADMIN_USERNAME", ""),
    ADMIN_PASSWORD=os.getenv("ADMIN_PASSWORD", ""),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "").lower() == "true",
)
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///students.db")
db = SQLAlchemy(app)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_AGE, MAX_AGE = 16, 100


class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(50), nullable=False)
    last_name = db.Column(db.String(50), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True)
    age = db.Column(db.Integer, nullable=False)
    field = db.Column(db.String(100), nullable=False)
    grades = db.relationship("Grade", backref="student", cascade="all, delete-orphan")
    absences = db.relationship("Absence", backref="student", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "email": self.email,
            "age": self.age,
            "field": self.field,
        }


DAYS = {1: "Lundi", 2: "Mardi", 3: "Mercredi", 4: "Jeudi", 5: "Vendredi", 6: "Samedi"}
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ClassSession(db.Model):
    """Un créneau de cours de l'emploi du temps."""

    __tablename__ = "class_session"
    id = db.Column(db.Integer, primary_key=True)
    subject = db.Column(db.String(100), nullable=False)
    teacher = db.Column(db.String(100), nullable=False)
    room = db.Column(db.String(50), nullable=False)
    day = db.Column(db.Integer, nullable=False)  # 1 = lundi ... 6 = samedi
    start_time = db.Column(db.String(5), nullable=False)  # "HH:MM"
    end_time = db.Column(db.String(5), nullable=False)
    field = db.Column(db.String(100), nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "subject": self.subject,
            "teacher": self.teacher,
            "room": self.room,
            "day": self.day,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "field": self.field,
        }


KINDS = ("Contrôle", "TP", "Projet", "Examen")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def weighted(pairs):
    """Moyenne pondérée d'une liste de couples (valeur, coefficient)."""
    total = sum(w for _, w in pairs)
    return round(sum(v * w for v, w in pairs) / total, 2) if total else None


def full_name(person):
    return f"{person.first_name} {person.last_name}" if person else None


class Teacher(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(50), nullable=False)
    last_name = db.Column(db.String(50), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True)
    phone = db.Column(db.String(30))
    speciality = db.Column(db.String(100))
    modules = db.relationship("Module", backref="teacher")  # supprimer un prof désaffecte ses modules
    accounts = db.relationship("User", backref="teacher")

    def to_dict(self):
        return {
            "id": self.id, "first_name": self.first_name, "last_name": self.last_name,
            "email": self.email, "phone": self.phone, "speciality": self.speciality,
            "modules": [m.name for m in self.modules],
        }


class Module(db.Model):
    """Une matière, rattachée à une filière et affectée (ou non) à un professeur."""

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), nullable=False, unique=True)
    name = db.Column(db.String(100), nullable=False)
    field = db.Column(db.String(100), nullable=False)
    coefficient = db.Column(db.Float, nullable=False, default=1.0)
    hours = db.Column(db.Integer, nullable=False, default=30)
    teacher_id = db.Column(db.Integer, db.ForeignKey("teacher.id"))
    grades = db.relationship("Grade", backref="module", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id, "code": self.code, "name": self.name, "field": self.field,
            "coefficient": self.coefficient, "hours": self.hours, "teacher_id": self.teacher_id,
            "teacher": full_name(self.teacher),
            "average": weighted([(g.value, g.coefficient) for g in self.grades]),
            "grade_count": len(self.grades),
        }


class Grade(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    module_id = db.Column(db.Integer, db.ForeignKey("module.id"), nullable=False)
    value = db.Column(db.Float, nullable=False)  # sur 20
    kind = db.Column(db.String(20), nullable=False)
    coefficient = db.Column(db.Float, nullable=False, default=1.0)
    date = db.Column(db.String(10), nullable=False)  # AAAA-MM-JJ

    def to_dict(self):
        return {
            "id": self.id, "student_id": self.student_id, "module_id": self.module_id,
            "student": full_name(self.student), "field": self.student.field,
            "module": self.module.name, "module_code": self.module.code,
            "value": self.value, "kind": self.kind, "coefficient": self.coefficient, "date": self.date,
        }


ROLES = ("admin", "scolarite", "professeur")


class User(db.Model):
    """Compte de connexion créé par l'administrateur."""

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False, unique=True)
    full_name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey("teacher.id"))
    password_hash = db.Column(db.String(255), nullable=False)

    def _set_password(self, value):
        self.password_hash = generate_password_hash(value)

    password = property(fset=_set_password)  # écriture seule : le mot de passe n'est jamais relu

    def to_dict(self):
        return {"id": self.id, "username": self.username, "full_name": self.full_name, "role": self.role,
                "teacher_id": self.teacher_id, "teacher": full_name(self.teacher)}


class Absence(db.Model):
    """Vie scolaire : absences et retards."""

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    date = db.Column(db.String(10), nullable=False)
    kind = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.String(200))

    def to_dict(self):
        return {"id": self.id, "student_id": self.student_id, "student": full_name(self.student),
                "field": self.student.field, "date": self.date, "kind": self.kind,
                "status": self.status, "reason": self.reason}


with app.app_context():
    db.create_all()


def validate(data, partial=False):
    """Retourne (valeurs nettoyées, erreurs par champ)."""
    clean, errors = {}, {}
    limits = {"first_name": 50, "last_name": 50, "field": 100}

    for name, max_len in limits.items():
        if name not in data:
            if not partial:
                errors[name] = "Champ requis."
            continue
        value = str(data[name]).strip()
        if not value:
            errors[name] = "Ne peut pas être vide."
        elif len(value) > max_len:
            errors[name] = f"{max_len} caractères maximum."
        else:
            clean[name] = value

    if "email" in data:
        email = str(data["email"]).strip().lower()
        if not EMAIL_RE.match(email) or len(email) > 120:
            errors["email"] = "Adresse e-mail invalide."
        else:
            clean["email"] = email
    elif not partial:
        errors["email"] = "Champ requis."

    if "age" in data:
        age = data["age"]
        if isinstance(age, bool) or not isinstance(age, int):
            errors["age"] = "L'âge doit être un nombre entier."
        elif not MIN_AGE <= age <= MAX_AGE:
            errors["age"] = f"L'âge doit être compris entre {MIN_AGE} et {MAX_AGE}."
        else:
            clean["age"] = age
    elif not partial:
        errors["age"] = "Champ requis."

    return clean, errors


def invalid(errors, status=400):
    return jsonify({"error": "Données invalides", "details": errors}), status


def email_taken(email, exclude_id=None):
    query = Student.query.filter_by(email=email)
    if exclude_id is not None:
        query = query.filter(Student.id != exclude_id)
    return query.first() is not None


# Interface web
@app.route("/")
def index():
    return render_template("index.html")


SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
PROTECTED = ("/students", "/schedule", "/teachers", "/modules", "/grades", "/users", "/absences")


def auth_payload():
    username = session.get("admin_username")
    return {"authenticated": username is not None, "username": username,
            "role": session.get("role", "admin") if username else None,
            "teacher_id": session.get("teacher_id") if username else None}


@app.route("/auth/status", methods=["GET"])
def auth_status():
    return jsonify(auth_payload())


def open_session(username, role, user_id=None, teacher_id=None):
    session.clear()
    session.update(admin_username=username, role=role, user_id=user_id, teacher_id=teacher_id)
    return jsonify(auth_payload())


@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Corps JSON requis"}), 400

    username = app.config["ADMIN_USERNAME"]
    password = app.config["ADMIN_PASSWORD"]
    env_admin = bool(username and password)
    if not env_admin and User.query.count() == 0:
        return jsonify({"error": "La connexion n’est pas configurée sur le serveur."}), 503

    supplied_username = data.get("username")
    supplied_password = data.get("password")
    if not isinstance(supplied_username, str) or not isinstance(supplied_password, str):
        return jsonify({"error": "Nom d’utilisateur et mot de passe requis."}), 400
    if env_admin:
        valid_username = hmac.compare_digest(supplied_username.encode(), username.encode())
        valid_password = hmac.compare_digest(supplied_password.encode(), password.encode())
        if valid_username and valid_password:
            return open_session(username, "admin")
    user = User.query.filter(db.func.lower(User.username) == supplied_username.strip().lower()).first()
    if user and check_password_hash(user.password_hash, supplied_password):
        return open_session(user.username, user.role, user.id, user.teacher_id)
    return jsonify({"error": "Nom d’utilisateur ou mot de passe incorrect."}), 401


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"authenticated": False})


def teacher_may_write():
    """Un professeur ne saisit des notes que dans ses modules ; il peut aussi signaler des absences."""
    if request.path.startswith("/absences"):
        return True
    if not request.path.startswith("/grades"):
        return False
    data = request.get_json(silent=True)
    ids = [data["module_id"]] if isinstance(data, dict) and "module_id" in data else []
    match = re.fullmatch(r"/grades/(\d+)", request.path)
    grade = db.session.get(Grade, int(match.group(1))) if match else None
    if grade:
        ids.append(grade.module_id)
    for module_id in ids:
        module = db.session.get(Module, module_id) if isinstance(module_id, int) else None
        if module is not None and (session.get("teacher_id") is None or module.teacher_id != session.get("teacher_id")):
            return False
    return True


@app.before_request
def require_admin_login():
    if not (request.path.startswith(PROTECTED) or request.path == "/stats"):
        return None
    if not session.get("admin_username"):
        return jsonify({"error": "Connexion requise."}), 401
    role = session.get("role", "admin")
    if role == "admin":
        return None
    if request.path.startswith("/users") or (
        role == "professeur" and request.method not in SAFE_METHODS and not teacher_may_write()
    ):
        return jsonify({"error": "Action non autorisée pour votre rôle."}), 403
    return None


# Endpoint de santé (probes Kubernetes)
@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200


# READ : liste
@app.route("/students", methods=["GET"])
def list_students():
    students = Student.query.order_by(Student.last_name, Student.first_name).all()
    return jsonify([s.to_dict() for s in students])


@app.route("/stats", methods=["GET"])
def stats():
    fields = (
        db.session.query(Student.field, db.func.count(Student.id).label("total"))
        .group_by(Student.field)
        .order_by(db.func.count(Student.id).desc(), Student.field)
        .all()
    )
    total_students = Student.query.count()
    average_age = db.session.query(db.func.avg(Student.age)).scalar()
    values = [v for (v,) in db.session.query(Grade.value)]
    ranked = [(full_name(s), summary(s)[1]) for s in Student.query]
    ranked = sorted((r for r in ranked if r[1] is not None), key=lambda r: -r[1])
    return jsonify({
        "total_students": total_students,
        "average_age": round(average_age, 1) if average_age is not None else None,
        "field_count": len(fields),
        "top_field": fields[0][0] if fields else None,
        "top_field_count": fields[0][1] if fields else 0,
        "total_sessions": ClassSession.query.count(),
        "total_teachers": Teacher.query.count(),
        "total_modules": Module.query.count(),
        "total_grades": len(values),
        "average_grade": round(sum(values) / len(values), 2) if values else None,
        "grade_distribution": [
            [label, sum(lo <= v < hi for v in values)]
            for label, lo, hi in (("0–5", 0, 5), ("5–10", 5, 10), ("10–15", 10, 15), ("15–20", 15, 20.01))
        ],
        "students_by_field": [{"field": f, "count": n} for f, n in fields],
        "top_students": [[n, avg] for n, avg in ranked[:5]],
        "success_rate": round(100 * sum(avg >= 10 for _, avg in ranked) / len(ranked)) if ranked else None,
    })


@app.route("/students/export.csv", methods=["GET"])
def export_students():
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["ID", "Prénom", "Nom", "E-mail", "Âge", "Filière"])
    students = Student.query.order_by(Student.last_name, Student.first_name).all()
    for student in students:
        values = [
            student.id,
            student.first_name,
            student.last_name,
            student.email,
            student.age,
            student.field,
        ]
        writer.writerow([
            "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
            else value
            for value in values
        ])
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=etudiants.csv"},
    )


# READ : un étudiant
@app.route("/students/<int:student_id>", methods=["GET"])
def get_student(student_id):
    return jsonify(db.get_or_404(Student, student_id).to_dict())


# CREATE
@app.route("/students", methods=["POST"])
def create_student():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Corps JSON requis"}), 400
    clean, errors = validate(data)
    if errors:
        return invalid(errors)
    if email_taken(clean["email"]):
        return invalid({"email": "Cette adresse e-mail est déjà utilisée."}, 409)
    student = Student(**clean)
    db.session.add(student)
    db.session.commit()
    return jsonify(student.to_dict()), 201


# UPDATE
@app.route("/students/<int:student_id>", methods=["PUT"])
def update_student(student_id):
    student = db.get_or_404(Student, student_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Corps JSON requis"}), 400
    clean, errors = validate(data, partial=True)
    if errors:
        return invalid(errors)
    if "email" in clean and email_taken(clean["email"], exclude_id=student_id):
        return invalid({"email": "Cette adresse e-mail est déjà utilisée."}, 409)
    for key, value in clean.items():
        setattr(student, key, value)
    db.session.commit()
    return jsonify(student.to_dict())


# DELETE
@app.route("/students/<int:student_id>", methods=["DELETE"])
def delete_student(student_id):
    student = db.get_or_404(Student, student_id)
    db.session.delete(student)
    db.session.commit()
    return "", 204


# ---------------------------------------------------------------------------
# Emploi du temps
# ---------------------------------------------------------------------------
def validate_session(data, partial=False):
    clean, errors = {}, {}
    limits = {"subject": 100, "teacher": 100, "room": 50, "field": 100}

    for name, max_len in limits.items():
        if name not in data:
            if not partial:
                errors[name] = "Champ requis."
            continue
        value = str(data[name]).strip()
        if not value:
            errors[name] = "Ne peut pas être vide."
        elif len(value) > max_len:
            errors[name] = f"{max_len} caractères maximum."
        else:
            clean[name] = value

    if "day" in data:
        day = data["day"]
        if isinstance(day, bool) or not isinstance(day, int) or day not in DAYS:
            errors["day"] = "Le jour doit être compris entre 1 (lundi) et 6 (samedi)."
        else:
            clean["day"] = day
    elif not partial:
        errors["day"] = "Champ requis."

    for name in ("start_time", "end_time"):
        if name not in data:
            if not partial:
                errors[name] = "Champ requis."
            continue
        value = str(data[name]).strip()
        if TIME_RE.match(value):
            clean[name] = value
        else:
            errors[name] = "Heure invalide (format HH:MM)."

    return clean, errors


def check_session(values, exclude_id=None):
    """Vérifie l'ordre des heures et les conflits. Retourne (erreurs, statut HTTP)."""
    if values["start_time"] >= values["end_time"]:
        return {"end_time": "L'heure de fin doit être après l'heure de début."}, 400

    query = ClassSession.query.filter(
        ClassSession.day == values["day"],
        ClassSession.start_time < values["end_time"],
        ClassSession.end_time > values["start_time"],
    )
    if exclude_id is not None:
        query = query.filter(ClassSession.id != exclude_id)

    errors = {}
    for other in query.all():
        slot = f"de {other.start_time} à {other.end_time} ({other.subject})"
        if other.room.lower() == values["room"].lower():
            errors.setdefault("room", f"La salle {other.room} est déjà occupée {slot}.")
        if other.field.lower() == values["field"].lower():
            errors.setdefault("field", f"Cette filière a déjà un cours {slot}.")
        if other.teacher.lower() == values["teacher"].lower():
            errors.setdefault("teacher", f"{other.teacher} enseigne déjà {slot}.")
    return errors, (409 if errors else 0)


# READ : emploi du temps (filtres facultatifs ?field=...&day=...)
@app.route("/schedule", methods=["GET"])
def list_schedule():
    query = ClassSession.query
    field = request.args.get("field", "").strip()
    if field:
        query = query.filter(db.func.lower(ClassSession.field) == field.lower())
    day = request.args.get("day", type=int)
    if day:
        query = query.filter(ClassSession.day == day)
    sessions = query.order_by(ClassSession.day, ClassSession.start_time).all()
    return jsonify([x.to_dict() for x in sessions])


@app.route("/schedule/<int:session_id>", methods=["GET"])
def get_session(session_id):
    return jsonify(db.get_or_404(ClassSession, session_id).to_dict())


# CREATE
@app.route("/schedule", methods=["POST"])
def create_session():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Corps JSON requis"}), 400
    clean, errors = validate_session(data)
    if errors:
        return invalid(errors)
    errors, status = check_session(clean)
    if errors:
        return invalid(errors, status)
    session = ClassSession(**clean)
    db.session.add(session)
    db.session.commit()
    return jsonify(session.to_dict()), 201


# UPDATE
@app.route("/schedule/<int:session_id>", methods=["PUT"])
def update_session(session_id):
    session = db.get_or_404(ClassSession, session_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Corps JSON requis"}), 400
    clean, errors = validate_session(data, partial=True)
    if errors:
        return invalid(errors)
    errors, status = check_session({**session.to_dict(), **clean}, exclude_id=session_id)
    if errors:
        return invalid(errors, status)
    for key, value in clean.items():
        setattr(session, key, value)
    db.session.commit()
    return jsonify(session.to_dict())


# DELETE
@app.route("/schedule/<int:session_id>", methods=["DELETE"])
def delete_session(session_id):
    session = db.get_or_404(ClassSession, session_id)
    db.session.delete(session)
    db.session.commit()
    return "", 204


# Emploi du temps d'un étudiant = celui de sa filière
@app.route("/students/<int:student_id>/schedule", methods=["GET"])
def student_schedule(student_id):
    student = db.get_or_404(Student, student_id)
    sessions = (
        ClassSession.query.filter(db.func.lower(ClassSession.field) == student.field.lower())
        .order_by(ClassSession.day, ClassSession.start_time)
        .all()
    )
    return jsonify([x.to_dict() for x in sessions])


# ---------------------------------------------------------------------------
# Professeurs, modules (affectation) et notes
# ---------------------------------------------------------------------------
def csv_safe(value):
    """Neutralise les formules lors de l'ouverture du CSV dans un tableur."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def clean_fields(data, spec, partial=False):
    """Valide `data` selon `spec` = {champ: (type, requis, paramètre)}."""
    clean, errors = {}, {}
    for name, (kind, required, arg) in spec.items():
        if name not in data:
            if required and not partial:
                errors[name] = "Champ requis."
            continue
        value = data[name]
        if value is None or (isinstance(value, str) and not value.strip()):
            if required:
                errors[name] = "Ne peut pas être vide."
            else:
                clean[name] = None
            continue
        if kind in ("str", "email"):
            value = str(value).strip()
            limit = 120 if kind == "email" else arg
            if len(value) > limit:
                errors[name] = f"{limit} caractères maximum."
            elif kind == "email" and not EMAIL_RE.match(value):
                errors[name] = "Adresse e-mail invalide."
            else:
                clean[name] = value.lower() if kind == "email" else value
        elif kind == "pwd":
            if not 6 <= len(str(value)) <= 100:
                errors[name] = "6 caractères minimum."
            else:
                clean[name] = str(value)
        elif kind == "num":
            lo, hi, integer = arg
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
            if not ok or (integer and not isinstance(value, int)) or not lo <= value <= hi:
                errors[name] = f"Nombre {'entier ' if integer else ''}compris entre {lo} et {hi} requis."
            else:
                clean[name] = value
        elif kind == "choice":
            if value in arg:
                clean[name] = value
            else:
                errors[name] = "Valeur invalide."
        else:  # date AAAA-MM-JJ
            try:
                if not DATE_RE.match(str(value)):
                    raise ValueError
                date.fromisoformat(value)
                clean[name] = value
            except ValueError:
                errors[name] = "Date invalide (format AAAA-MM-JJ)."
    return clean, errors


def register_crud(path, model, spec, order, unique=(), refs=None, filters=(), defaults=None, check=None, guard=None):
    """Génère GET (liste/un), POST, PUT et DELETE pour un modèle."""
    ep = model.__name__.lower()

    def save(obj):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Corps JSON requis"}), 400
        clean, errors = clean_fields(data, spec, partial=obj is not None)
        for key, ref in (refs or {}).items():
            if clean.get(key) is not None and db.session.get(ref, clean[key]) is None:
                errors[key] = "Élément introuvable."
        if check:
            errors.update(check(clean, obj))
        if errors:
            return invalid(errors)
        for col in unique:
            if clean.get(col):
                clash = model.query.filter(db.func.lower(getattr(model, col)) == clean[col].lower())
                if obj is not None:
                    clash = clash.filter(model.id != obj.id)
                if clash.first():
                    return invalid({col: "Cette valeur est déjà utilisée."}, 409)
        for key, default in (defaults() if defaults else {}).items():
            if clean.get(key) is None:
                if obj is None:
                    clean[key] = default
                else:
                    clean.pop(key, None)
        if obj is None:
            obj, status = model(**clean), 201
            db.session.add(obj)
        else:
            for key, value in clean.items():
                setattr(obj, key, value)
            status = 200
        db.session.commit()
        return jsonify(obj.to_dict()), status

    def list_all():
        query = model.query
        for col in filters:
            value = request.args.get(col, type=int)
            if value:
                query = query.filter(getattr(model, col) == value)
        return jsonify([x.to_dict() for x in query.order_by(*order).all()])

    def delete(oid):
        obj = db.get_or_404(model, oid)
        if guard and guard(obj):
            return jsonify({"error": guard(obj)}), 409
        db.session.delete(obj)
        db.session.commit()
        return "", 204

    app.add_url_rule(path, ep + "_list", list_all, methods=["GET"])
    app.add_url_rule(path, ep + "_create", lambda: save(None), methods=["POST"])
    app.add_url_rule(f"{path}/<int:oid>", ep + "_get", lambda oid: jsonify(db.get_or_404(model, oid).to_dict()))
    app.add_url_rule(f"{path}/<int:oid>", ep + "_update", lambda oid: save(db.get_or_404(model, oid)), methods=["PUT"])
    app.add_url_rule(f"{path}/<int:oid>", ep + "_delete", delete, methods=["DELETE"])


register_crud("/teachers", Teacher, {
    "first_name": ("str", True, 50), "last_name": ("str", True, 50), "email": ("email", True, None),
    "phone": ("str", False, 30), "speciality": ("str", False, 100),
}, (Teacher.last_name, Teacher.first_name), unique=("email",))

register_crud("/modules", Module, {
    "code": ("str", True, 20), "name": ("str", True, 100), "field": ("str", True, 100),
    "coefficient": ("num", True, (0.5, 10, False)), "hours": ("num", True, (1, 500, True)),
    "teacher_id": ("num", False, (1, 2**31, True)),  # affectation : null = non affecté
}, (Module.field, Module.code), unique=("code",), refs={"teacher_id": Teacher})

register_crud("/grades", Grade, {
    "student_id": ("num", True, (1, 2**31, True)), "module_id": ("num", True, (1, 2**31, True)),
    "value": ("num", True, (0, 20, False)), "kind": ("choice", True, KINDS),
    "coefficient": ("num", False, (0.5, 10, False)), "date": ("date", False, None),
}, (Grade.date.desc(), Grade.id.desc()), refs={"student_id": Student, "module_id": Module},
    filters=("student_id", "module_id"),
    defaults=lambda: {"coefficient": 1.0, "date": date.today().isoformat()})


def check_user(clean, obj):
    errors = {}
    role = clean.get("role", obj.role if obj else None)
    teacher_id = clean["teacher_id"] if "teacher_id" in clean else (obj.teacher_id if obj else None)
    if role == "professeur" and teacher_id is None:
        errors["teacher_id"] = "Un compte Professeur doit être lié à un professeur."
    reserved = app.config["ADMIN_USERNAME"].lower()
    if reserved and (clean.get("username") or "").lower() == reserved:
        errors["username"] = "Cet identifiant est réservé."
    return errors


register_crud("/users", User, {
    "username": ("str", True, 50), "full_name": ("str", True, 100), "role": ("choice", True, ROLES),
    "teacher_id": ("num", False, (1, 2**31, True)), "password": ("pwd", True, None),
}, (User.username,), unique=("username",), refs={"teacher_id": Teacher}, check=check_user,
    guard=lambda u: "Vous ne pouvez pas supprimer votre propre compte." if u.id == session.get("user_id") else None)

register_crud("/absences", Absence, {
    "student_id": ("num", True, (1, 2**31, True)), "date": ("date", False, None),
    "kind": ("choice", True, ("Absence", "Retard")), "status": ("choice", True, ("Justifiée", "Non justifiée")),
    "reason": ("str", False, 200),
}, (Absence.date.desc(), Absence.id.desc()), refs={"student_id": Student}, filters=("student_id",),
    defaults=lambda: {"date": date.today().isoformat()})


@app.route("/grades/export.csv", methods=["GET"])
def export_grades():
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Étudiant", "Filière", "Module", "Type", "Note /20", "Coefficient", "Date"])
    for grade in Grade.query.order_by(Grade.date, Grade.id):
        d = grade.to_dict()
        writer.writerow([csv_safe(d[k]) for k in ("student", "field", "module", "kind", "value", "coefficient", "date")])
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=notes.csv"},
    )


def mention(average):
    if average is None:
        return None
    for floor, label in ((16, "Très bien"), (14, "Bien"), (12, "Assez bien"), (10, "Passable")):
        if average >= floor:
            return label
    return "Insuffisant"


def summary(student):
    """Moyennes par module (pondérées par coefficient de note) puis moyenne générale."""
    by_module = {}
    for g in student.grades:
        by_module.setdefault(g.module, []).append(g)
    modules = [{
        "module": m.name, "code": m.code, "coefficient": m.coefficient,
        "teacher": full_name(m.teacher),
        "grades": [g.to_dict() for g in sorted(gs, key=lambda g: (g.date, g.id))],
        "average": weighted([(g.value, g.coefficient) for g in gs]),
    } for m, gs in sorted(by_module.items(), key=lambda item: item[0].name)]
    return modules, weighted([(x["average"], x["coefficient"]) for x in modules])


# Bulletin : moyennes, mention et rang dans la filière
@app.route("/students/<int:student_id>/bulletin", methods=["GET"])
def student_bulletin(student_id):
    student = db.get_or_404(Student, student_id)
    modules, average = summary(student)
    peers = Student.query.filter(db.func.lower(Student.field) == student.field.lower()).all()
    peer_averages = [a for a in (summary(p)[1] for p in peers) if a is not None]
    today = date.today()
    start = today.year if today.month >= 9 else today.year - 1
    rows = student.absences
    return jsonify({
        "academic_year": f"{start}-{start + 1}", "issued_on": today.isoformat(),
        "absences": {"absences": sum(r.kind == "Absence" for r in rows), "late": sum(r.kind == "Retard" for r in rows),
                     "unjustified": sum(r.status == "Non justifiée" for r in rows)},
        "student": student.to_dict(), "modules": modules, "average": average,
        "mention": mention(average),
        "rank": 1 + sum(a > average for a in peer_averages) if average is not None else None,
        "class_size": len(peer_averages),
    })


if __name__ == "__main__":
    if not (app.config["ADMIN_USERNAME"] and app.config["ADMIN_PASSWORD"]):
        app.config.update(ADMIN_USERNAME="admin", ADMIN_PASSWORD="admin123")
        print("Mode développement : connexion par défaut admin / admin123. "
              "Définissez ADMIN_USERNAME et ADMIN_PASSWORD (et SECRET_KEY) en production.")
    app.run(host="0.0.0.0", port=5000, debug=True)
