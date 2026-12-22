from flask_babel import get_locale
from flask_babel import gettext as _
from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for)

from ..extensions import db, limiter
from ..models import Evaluacion, Pregunta, TestBorrador
from ..security import consentimiento_requerido, login_required
from ..services.preguntas import textos_preguntas
from ..services.scoring import calcular_y_guardar_bat12, nivel_riesgo

bp = Blueprint("test", __name__)

DIMENSIONES_COLS = (("agotamiento", "dim_agotamiento"), ("distanciamiento", "dim_distanciamiento"),
                    ("cognitivo", "dim_cognitivo"), ("emocional", "dim_emocional"))


def _borrador():
    b = db.session.get(TestBorrador, session["user_id"])
    return {int(k): v for k, v in (b.respuestas if b else {}).items()}


def _preguntas_activas():
    return Pregunta.query.filter_by(es_activo=True).order_by(Pregunta.id).all()


@bp.route("/test")
@consentimiento_requerido
def realizar_test():
    textos, borrador = textos_preguntas(), _borrador()
    preguntas = [{"id": p.id, "texto": textos[p.id], "valor": borrador.get(p.id)} for p in _preguntas_activas()]
    return render_template(
        "test.html", preguntas=preguntas, respondidas=sum(1 for p in preguntas if p["valor"])
    )


@bp.route("/test/responder", methods=["POST"])
@consentimiento_requerido
def responder():
    """Autoguardado: fusiona en el borrador los campos pregunta_<id> marcados hasta ahora."""
    ids = {p.id for p in _preguntas_activas()}
    try:
        nuevas = {}
        for campo, valor in request.form.items():
            if not campo.startswith("pregunta_"):
                continue
            pid, valor = int(campo.removeprefix("pregunta_")), int(valor)
            if pid not in ids or not 1 <= valor <= 5:
                raise ValueError
            nuevas[str(pid)] = valor
        if not nuevas:
            raise ValueError
    except ValueError:
        abort(400)

    b = db.session.get(TestBorrador, session["user_id"])
    if not b:
        b = TestBorrador(usuario_id=session["user_id"], respuestas={})
        db.session.add(b)
    b.respuestas = {**b.respuestas, **nuevas}  # reasignar: JSON no detecta mutaciones
    db.session.commit()
    return "", 204


@bp.route("/procesar_test", methods=["POST"])
@consentimiento_requerido
@limiter.limit("10 per hour")  # cada envío puede llamar a Gemini
def procesar_test():
    datos = {f"pregunta_{k}": v for k, v in _borrador().items()} | request.form.to_dict()
    try:
        exito, resultado = calcular_y_guardar_bat12(session["user_id"], datos, str(get_locale()))
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Error al guardar el test")
        flash(_("Error inesperado al procesar tu test. Inténtalo de nuevo."), "error")
        return redirect(url_for("test.realizar_test"))

    if not exito:
        flash(_("Error al procesar: %(e)s", e=resultado), "error")
        return redirect(url_for("test.realizar_test"))
    TestBorrador.query.filter_by(usuario_id=session["user_id"]).delete()
    db.session.commit()
    return redirect(url_for("test.resultado", evaluacion_id=resultado.id))


@bp.route("/resultado/<int:evaluacion_id>")
@login_required
def resultado(evaluacion_id):
    ev = db.session.get(Evaluacion, evaluacion_id)
    if not ev or ev.usuario_id != session["user_id"]:
        abort(404)
    todas = Evaluacion.query.filter_by(usuario_id=ev.usuario_id).order_by(Evaluacion.fecha, Evaluacion.id).all()
    previa = next((e for e in reversed(todas) if (e.fecha, e.id) < (ev.fecha, ev.id)), None)
    dims = []
    for clave, col in DIMENSIONES_COLS:
        valor = float(getattr(ev, col))
        dims.append({"clave": clave, "valor": valor,
                     "delta": round(valor - float(getattr(previa, col)), 2) if previa else None})
    return render_template(
        "resultado.html", ev=ev, previa=previa, tendencia=todas, dims=dims,
        mayor=max(dims, key=lambda d: d["valor"])["clave"], nivel=nivel_riesgo(float(ev.puntuacion_total)),
        delta=round(float(ev.puntuacion_total) - float(previa.puntuacion_total), 2) if previa else None,
    )


@bp.route("/historial")
@login_required
def historial():
    textos = textos_preguntas()
    evaluaciones = (
        Evaluacion.query.filter_by(usuario_id=session["user_id"]).order_by(Evaluacion.fecha.desc()).all()
    )
    for ev in evaluaciones:
        ev.detalles = [
            {"pregunta_id": r.pregunta_id, "texto": textos.get(r.pregunta_id, f"Pregunta {r.pregunta_id}"), "valor": r.valor}
            for r in sorted(ev.respuestas, key=lambda r: r.pregunta_id)
        ]
    return render_template("historial.html", evaluaciones=evaluaciones)
