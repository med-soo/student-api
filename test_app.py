import re
import csv
import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest

from app import app, db

VALID = {
    "first_name": "Sara",
    "last_name": "Benali",
    "email": "sara.benali@example.com",
    "age": 22,
    "field": "Data Science",
}


EMPTY_EXTRA = {
    "total_teachers": 0, "total_modules": 0, "total_grades": 0, "average_grade": None,
    "grade_distribution": [["0–5", 0], ["5–10", 0], ["10–15", 0], ["15–20", 0]],
    "students_by_field": [], "top_students": [], "success_rate": None,
}


@pytest.fixture
def client():
    app.config["TESTING"] = True
    app.config.update(
        SECRET_KEY="test-session-secret",
        ADMIN_USERNAME="admin",
        ADMIN_PASSWORD="test-password",
    )
    with app.app_context():
        db.drop_all()
        db.create_all()
    test_client = app.test_client()
    response = test_client.post(
        "/login",
        json={"username": "admin", "password": "test-password"},
    )
    assert response.status_code == 200
    return test_client


def create(client, **overrides):
    return client.post("/students", json={**VALID, **overrides})


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok"}


def test_home_page(client):
    assert client.get("/").status_code == 200


def test_login_protects_api_and_logout(client):
    anonymous = app.test_client()
    assert anonymous.get("/students").status_code == 401
    assert anonymous.get("/schedule").status_code == 401
    assert anonymous.get("/stats").status_code == 401

    assert client.get("/auth/status").get_json() == {
        "authenticated": True,
        "username": "admin",
        "role": "admin",
        "teacher_id": None,
    }
    assert client.post("/logout").get_json() == {"authenticated": False}
    assert client.get("/students").status_code == 401


def test_login_rejects_invalid_credentials(client):
    anonymous = app.test_client()
    response = anonymous.post(
        "/login",
        json={"username": "admin", "password": "wrong"},
    )
    assert response.status_code == 401
    assert anonymous.get("/students").status_code == 401


def test_create_and_get(client):
    r = create(client)
    assert r.status_code == 201
    student = r.get_json()
    assert student["id"] == 1 and student["email"] == VALID["email"]
    r = client.get(f"/students/{student['id']}")
    assert r.status_code == 200 and r.get_json()["first_name"] == "Sara"


def test_list(client):
    assert client.get("/students").get_json() == []
    create(client)
    create(client, email="omar@example.com", first_name="Omar", last_name="Alaoui")
    assert len(client.get("/students").get_json()) == 2


def test_stats(client):
    assert client.get("/stats").get_json() == {
        "total_students": 0,
        "average_age": None,
        "field_count": 0,
        "top_field": None,
        "top_field_count": 0,
        "total_sessions": 0,
        **EMPTY_EXTRA,
    }

    create(client)
    add_session(client)
    assert client.get("/stats").get_json() == {
        "total_students": 1,
        "average_age": 22.0,
        "field_count": 1,
        "top_field": "Data Science",
        "top_field_count": 1,
        "total_sessions": 1,
        **{**EMPTY_EXTRA, "students_by_field": [{"field": "Data Science", "count": 1}]},
    }


def test_export_students_csv_escapes_spreadsheet_formulas(client):
    create(client, first_name="=1+1")

    response = client.get("/students/export.csv")

    assert response.status_code == 200
    assert response.headers["Content-Disposition"] == "attachment; filename=etudiants.csv"
    assert next(csv.reader(response.text.splitlines())) == [
        "ID", "Prénom", "Nom", "E-mail", "Âge", "Filière",
    ]
    row = list(csv.reader(response.text.splitlines()))[1]
    assert row[1] == "'=1+1"


def test_update(client):
    sid = create(client).get_json()["id"]
    r = client.put(f"/students/{sid}", json={"age": 23, "field": "IA"})
    assert r.status_code == 200
    assert r.get_json()["age"] == 23 and r.get_json()["field"] == "IA"
    assert r.get_json()["last_name"] == "Benali"


def test_delete(client):
    sid = create(client).get_json()["id"]
    assert client.delete(f"/students/{sid}").status_code == 204
    assert client.get(f"/students/{sid}").status_code == 404


def test_not_found(client):
    assert client.get("/students/999").status_code == 404
    assert client.put("/students/999", json={"age": 20}).status_code == 404
    assert client.delete("/students/999").status_code == 404


@pytest.mark.parametrize(
    "overrides, field",
    [
        ({"first_name": "  "}, "first_name"),
        ({"email": "pas-un-email"}, "email"),
        ({"age": "vingt"}, "age"),
        ({"age": 5}, "age"),
        ({"age": True}, "age"),
        ({"field": ""}, "field"),
    ],
)
def test_validation_errors(client, overrides, field):
    r = create(client, **overrides)
    assert r.status_code == 400
    assert field in r.get_json()["details"]


def test_missing_fields(client):
    r = client.post("/students", json={})
    assert r.status_code == 400
    assert set(r.get_json()["details"]) == {"first_name", "last_name", "email", "age", "field"}


def test_invalid_json_body(client):
    r = client.post("/students", data="nope", content_type="application/json")
    assert r.status_code == 400


def test_duplicate_email(client):
    create(client)
    r = create(client, email="SARA.BENALI@example.com")
    assert r.status_code == 409


def test_update_duplicate_email(client):
    create(client)
    other = create(client, email="omar@example.com").get_json()["id"]
    r = client.put(f"/students/{other}", json={"email": VALID["email"]})
    assert r.status_code == 409


# ---------------------------------------------------------------------------
# Emploi du temps
# ---------------------------------------------------------------------------
SESSION = {
    "subject": "Machine Learning",
    "teacher": "Dr. Alami",
    "room": "A101",
    "day": 1,
    "start_time": "08:30",
    "end_time": "10:30",
    "field": "Data Science",
}


def add_session(client, **overrides):
    return client.post("/schedule", json={**SESSION, **overrides})


def test_session_create_get_list(client):
    r = add_session(client)
    assert r.status_code == 201
    sid = r.get_json()["id"]
    assert client.get(f"/schedule/{sid}").get_json()["subject"] == "Machine Learning"
    assert len(client.get("/schedule").get_json()) == 1


def test_schedule_filters(client):
    add_session(client)
    add_session(client, field="Cybersécurité", room="B202", teacher="Pr. Idrissi", day=2)
    assert len(client.get("/schedule?field=data science").get_json()) == 1
    assert len(client.get("/schedule?day=2").get_json()) == 1
    assert client.get("/schedule?field=inconnue").get_json() == []


def test_schedule_is_sorted(client):
    add_session(client, day=3)
    add_session(client, day=1, room="B1", teacher="X", field="F2", start_time="14:00", end_time="16:00")
    add_session(client, day=1, room="B2", teacher="Y", field="F3")
    order = [(x["day"], x["start_time"]) for x in client.get("/schedule").get_json()]
    assert order == sorted(order)


@pytest.mark.parametrize(
    "overrides, field",
    [
        ({"day": 7}, "day"),
        ({"day": "lundi"}, "day"),
        ({"start_time": "25:00"}, "start_time"),
        ({"end_time": "10h30"}, "end_time"),
        ({"room": " "}, "room"),
        ({"subject": ""}, "subject"),
    ],
)
def test_session_validation(client, overrides, field):
    r = add_session(client, **overrides)
    assert r.status_code == 400
    assert field in r.get_json()["details"]


def test_session_missing_fields(client):
    r = client.post("/schedule", json={})
    assert r.status_code == 400
    assert len(r.get_json()["details"]) == 7


def test_end_before_start(client):
    r = add_session(client, start_time="10:00", end_time="09:00")
    assert r.status_code == 400
    assert "end_time" in r.get_json()["details"]


def test_conflicts(client):
    add_session(client)
    other = dict(teacher="Autre", field="Autre filière", room="Z9", start_time="09:00", end_time="11:00")
    r = add_session(client, **{**other, "room": "a101"})
    assert r.status_code == 409 and "room" in r.get_json()["details"]
    r = add_session(client, **{**other, "field": "data science"})
    assert r.status_code == 409 and "field" in r.get_json()["details"]
    r = add_session(client, **{**other, "teacher": "DR. ALAMI"})
    assert r.status_code == 409 and "teacher" in r.get_json()["details"]


def test_no_conflict_when_adjacent_or_other_day(client):
    add_session(client)
    assert add_session(client, start_time="10:30", end_time="12:30").status_code == 201
    assert add_session(client, day=2).status_code == 201


def test_session_update(client):
    sid = add_session(client).get_json()["id"]
    r = client.put(f"/schedule/{sid}", json={"room": "C303"})
    assert r.status_code == 200 and r.get_json()["room"] == "C303"
    # Se remettre sur son propre créneau n'est pas un conflit
    assert client.put(f"/schedule/{sid}", json={"start_time": "08:30"}).status_code == 200


def test_session_update_conflict(client):
    add_session(client)
    other = add_session(client, day=2).get_json()["id"]
    r = client.put(f"/schedule/{other}", json={"day": 1})
    assert r.status_code == 409


def test_session_delete_and_404(client):
    sid = add_session(client).get_json()["id"]
    assert client.delete(f"/schedule/{sid}").status_code == 204
    assert client.get(f"/schedule/{sid}").status_code == 404
    assert client.put("/schedule/999", json={"room": "X"}).status_code == 404
    assert client.delete("/schedule/999").status_code == 404


def test_student_schedule(client):
    add_session(client)
    add_session(client, field="Cybersécurité", room="B2", teacher="Pr. Idrissi")
    sid = create(client, field="data science").get_json()["id"]
    r = client.get(f"/students/{sid}/schedule")
    assert r.status_code == 200
    assert [x["subject"] for x in r.get_json()] == ["Machine Learning"]
    assert client.get("/students/999/schedule").status_code == 404


# ---------------------------------------------------------------------------
# Professeurs, modules (affectation) et notes
# ---------------------------------------------------------------------------
TEACHER = {"first_name": "Karim", "last_name": "Alami", "email": "K.Alami@example.com", "speciality": "IA"}
MODULE = {"code": "ML101", "name": "Machine Learning", "field": "Data Science", "coefficient": 3, "hours": 40}


def make(client, path, payload):
    r = client.post(path, json=payload)
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def test_new_routes_require_login(client):
    anonymous = app.test_client()
    for path in ("/teachers", "/modules", "/grades", "/grades/export.csv", "/students/1/bulletin"):
        assert anonymous.get(path).status_code == 401


def test_teacher_crud_and_unique_email(client):
    t = make(client, "/teachers", TEACHER)
    assert t["email"] == "k.alami@example.com" and t["modules"] == []
    assert client.post("/teachers", json={**TEACHER, "email": "K.ALAMI@example.com"}).status_code == 409
    r = client.put(f"/teachers/{t['id']}", json={"phone": "0600000000"})
    assert r.status_code == 200 and r.get_json()["phone"] == "0600000000"
    assert client.post("/teachers", json={}).get_json()["details"].keys() == {"first_name", "last_name", "email"}
    assert client.delete(f"/teachers/{t['id']}").status_code == 204
    assert client.get(f"/teachers/{t['id']}").status_code == 404


def test_module_assignment_and_unassignment(client):
    t = make(client, "/teachers", TEACHER)
    m = make(client, "/modules", {**MODULE, "teacher_id": t["id"]})
    assert m["teacher"] == "Karim Alami"
    assert client.get("/teachers").get_json()[0]["modules"] == ["Machine Learning"]
    assert client.put(f"/modules/{m['id']}", json={"teacher_id": 999}).status_code == 400
    assert client.put(f"/modules/{m['id']}", json={"teacher_id": None}).get_json()["teacher"] is None
    assert client.post("/modules", json={**MODULE, "code": "ml101"}).status_code == 409


def test_deleting_teacher_unassigns_modules(client):
    t = make(client, "/teachers", TEACHER)
    m = make(client, "/modules", {**MODULE, "teacher_id": t["id"]})
    assert client.delete(f"/teachers/{t['id']}").status_code == 204
    assert client.get(f"/modules/{m['id']}").get_json()["teacher_id"] is None


@pytest.mark.parametrize("overrides, field", [
    ({"coefficient": 0}, "coefficient"), ({"hours": 1.5}, "hours"), ({"code": ""}, "code"),
])
def test_module_validation(client, overrides, field):
    r = client.post("/modules", json={**MODULE, **overrides})
    assert r.status_code == 400 and field in r.get_json()["details"]


def grade_setup(client):
    sid = create(client).get_json()["id"]
    mid = make(client, "/modules", MODULE)["id"]
    return sid, mid


def test_grade_create_defaults_and_validation(client):
    sid, mid = grade_setup(client)
    g = make(client, "/grades", {"student_id": sid, "module_id": mid, "value": 15.5, "kind": "Examen"})
    assert g["coefficient"] == 1.0 and len(g["date"]) == 10 and g["student"] == "Sara Benali"
    base = {"student_id": sid, "module_id": mid, "value": 12, "kind": "TP"}
    for bad, field in [({"value": 21}, "value"), ({"value": -1}, "value"), ({"value": True}, "value"),
                       ({"kind": "Oral"}, "kind"), ({"date": "20/12/2026"}, "date"),
                       ({"student_id": 999}, "student_id"), ({"module_id": 999}, "module_id")]:
        r = client.post("/grades", json={**base, **bad})
        assert r.status_code == 400 and field in r.get_json()["details"], bad


def test_grade_update_filters_and_export(client):
    sid, mid = grade_setup(client)
    g = make(client, "/grades", {"student_id": sid, "module_id": mid, "value": 10, "kind": "TP", "date": "2026-01-10"})
    assert client.put(f"/grades/{g['id']}", json={"value": 18}).get_json()["value"] == 18
    other = create(client, email="o@example.com").get_json()["id"]
    make(client, "/grades", {"student_id": other, "module_id": mid, "value": 9, "kind": "TP"})
    assert len(client.get(f"/grades?student_id={sid}").get_json()) == 1
    assert len(client.get(f"/grades?module_id={mid}").get_json()) == 2
    r = client.get("/grades/export.csv")
    assert r.status_code == 200 and "notes.csv" in r.headers["Content-Disposition"]
    assert len(list(csv.reader(r.text.splitlines()))) == 3


def test_bulletin_weighted_averages_and_rank(client):
    s1 = create(client).get_json()["id"]
    s2 = create(client, email="o@example.com").get_json()["id"]
    ml = make(client, "/modules", MODULE)["id"]                                   # coef 3
    db_ = make(client, "/modules", {**MODULE, "code": "DB1", "name": "Bases", "coefficient": 1})["id"]
    for sid, mid, v, coef in [(s1, ml, 10, 1), (s1, ml, 16, 2), (s1, db_, 8, 1), (s2, ml, 12, 1)]:
        make(client, "/grades", {"student_id": sid, "module_id": mid, "value": v, "kind": "Contrôle", "coefficient": coef})
    b = client.get(f"/students/{s1}/bulletin").get_json()
    assert {m["code"]: m["average"] for m in b["modules"]} == {"ML101": 14.0, "DB1": 8.0}
    assert b["average"] == 12.5 and b["mention"] == "Assez bien"          # (14*3 + 8*1) / 4
    assert (b["rank"], b["class_size"]) == (1, 2)
    assert client.get(f"/students/{s2}/bulletin").get_json()["rank"] == 2
    assert client.get("/students/999/bulletin").status_code == 404


def test_bulletin_without_grades(client):
    sid = create(client).get_json()["id"]
    b = client.get(f"/students/{sid}/bulletin").get_json()
    assert b["modules"] == [] and b["average"] is None and b["mention"] is None and b["rank"] is None


def test_cascade_deletes_and_stats(client):
    sid, mid = grade_setup(client)
    make(client, "/grades", {"student_id": sid, "module_id": mid, "value": 14, "kind": "TP"})
    make(client, "/teachers", TEACHER)
    s = client.get("/stats").get_json()
    assert (s["total_teachers"], s["total_modules"], s["total_grades"], s["average_grade"]) == (1, 1, 1, 14.0)
    assert s["grade_distribution"][2] == ["10–15", 1]
    client.delete(f"/students/{sid}")
    assert client.get("/grades").get_json() == []
    sid2 = create(client, email="b@example.com").get_json()["id"]
    make(client, "/grades", {"student_id": sid2, "module_id": mid, "value": 12, "kind": "TP"})
    client.delete(f"/modules/{mid}")
    assert client.get("/grades").get_json() == []


# ---------------------------------------------------------------------------
# Comptes, rôles, vie scolaire, classement
# ---------------------------------------------------------------------------
def login_as(username, password):
    c = app.test_client()
    r = c.post("/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.get_json()
    return c, r.get_json()


def make_user(client, **kw):
    payload = {"username": "u1", "full_name": "Utilisateur", "role": "scolarite", "password": "secret1", **kw}
    return client.post("/users", json=payload)


def test_admin_creates_accounts_and_validation(client):
    r = make_user(client)
    assert r.status_code == 201 and "password" not in r.get_json() and "password_hash" not in r.get_json()
    assert make_user(client, username="U1").status_code == 409
    assert make_user(client, username="u2", password="123").get_json()["details"].keys() == {"password"}
    assert make_user(client, username="u3", role="chef").status_code == 400
    assert make_user(client, username="u4", role="professeur").get_json()["details"].keys() == {"teacher_id"}
    assert make_user(client, username="admin").status_code == 400  # identifiant réservé
    assert [u["username"] for u in client.get("/users").get_json()] == ["u1"]


def test_user_can_login_and_password_can_change(client):
    uid = make_user(client).get_json()["id"]
    c, info = login_as("u1", "secret1")
    assert (info["role"], info["username"]) == ("scolarite", "u1")
    assert app.test_client().post("/login", json={"username": "u1", "password": "bad"}).status_code == 401
    client.put(f"/users/{uid}", json={"password": "newpass1"})
    assert app.test_client().post("/login", json={"username": "u1", "password": "secret1"}).status_code == 401
    login_as("u1", "newpass1")


def test_scolarite_manages_data_but_not_accounts(client):
    make_user(client)
    c, _ = login_as("u1", "secret1")
    assert c.get("/users").status_code == 403 and c.post("/users", json={}).status_code == 403
    assert create(c).status_code == 201
    assert c.get("/stats").status_code == 200


def test_teacher_role_limited_to_own_modules(client):
    t1 = make(client, "/teachers", TEACHER)["id"]
    t2 = make(client, "/teachers", {**TEACHER, "email": "b@example.com"})["id"]
    mine = make(client, "/modules", {**MODULE, "teacher_id": t1})["id"]
    other = make(client, "/modules", {**MODULE, "code": "X1", "name": "Autre", "teacher_id": t2})["id"]
    sid = create(client).get_json()["id"]
    assert make_user(client, username="prof", role="professeur", teacher_id=t1).status_code == 201
    c, info = login_as("prof", "secret1")
    assert info["teacher_id"] == t1
    assert c.get("/students").status_code == 200 and c.get("/users").status_code == 403
    assert create(c, email="z@example.com").status_code == 403
    assert c.post("/modules", json=MODULE).status_code == 403
    ok = c.post("/grades", json={"student_id": sid, "module_id": mine, "value": 12, "kind": "TP"})
    assert ok.status_code == 201
    assert c.post("/grades", json={"student_id": sid, "module_id": other, "value": 12, "kind": "TP"}).status_code == 403
    foreign = make(client, "/grades", {"student_id": sid, "module_id": other, "value": 5, "kind": "TP"})["id"]
    assert c.put(f"/grades/{foreign}", json={"value": 20}).status_code == 403
    assert c.delete(f"/grades/{foreign}").status_code == 403
    assert c.put(f"/grades/{ok.get_json()['id']}", json={"module_id": other}).status_code == 403
    assert c.delete(f"/grades/{ok.get_json()['id']}").status_code == 204
    assert c.post("/absences", json={"student_id": sid, "kind": "Retard", "status": "Justifiée"}).status_code == 201


def test_cannot_delete_own_account_and_teacher_deletion_unlinks(client):
    t = make(client, "/teachers", TEACHER)["id"]
    uid = make_user(client, username="boss", role="admin").get_json()["id"]
    pid = make_user(client, username="prof", role="professeur", teacher_id=t).get_json()["id"]
    c, _ = login_as("boss", "secret1")
    assert c.delete(f"/users/{uid}").status_code == 409
    assert c.delete(f"/users/{pid}").status_code == 204


def test_absences_and_bulletin_header(client):
    sid = create(client).get_json()["id"]
    make(client, "/absences", {"student_id": sid, "kind": "Absence", "status": "Non justifiée", "reason": "Maladie"})
    make(client, "/absences", {"student_id": sid, "kind": "Retard", "status": "Justifiée", "date": "2026-10-01"})
    assert client.post("/absences", json={"student_id": sid, "kind": "Sieste", "status": "Justifiée"}).status_code == 400
    assert len(client.get(f"/absences?student_id={sid}").get_json()) == 2
    b = client.get(f"/students/{sid}/bulletin").get_json()
    assert b["absences"] == {"absences": 1, "late": 1, "unjustified": 1}
    assert re.fullmatch(r"\d{4}-\d{4}", b["academic_year"]) and len(b["issued_on"]) == 10
    client.delete(f"/students/{sid}")
    assert client.get("/absences").get_json() == []


def test_top_students_and_success_rate(client):
    mid = make(client, "/modules", MODULE)["id"]
    ids = [create(client, email=f"s{i}@example.com").get_json()["id"] for i in range(3)]
    for sid, v in zip(ids, (16, 12, 6)):
        make(client, "/grades", {"student_id": sid, "module_id": mid, "value": v, "kind": "Examen"})
    s = client.get("/stats").get_json()
    assert [a for _, a in s["top_students"]] == [16.0, 12.0, 6.0]
    assert s["success_rate"] == 67
