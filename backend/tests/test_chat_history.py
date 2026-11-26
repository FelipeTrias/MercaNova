"""Tests del historial del chat por sesión."""

import pytest
from sqlalchemy.orm import Session

from app.services.chat_history import last_shown_products, recent_messages, save_assistant_message, save_user_message
from tests.factories import make_product

SESSION = "session-0001"


def test_recent_messages_devuelve_los_ultimos_turnos_en_orden(db_session: Session) -> None:
    for turn in range(5):
        save_user_message(db_session, SESSION, f"pregunta {turn}")
        save_assistant_message(db_session, SESSION, f"respuesta {turn}", run_id=f"run_{turn}", payload={})
    save_user_message(db_session, "otra-sesion-01", "no debería aparecer")

    messages = recent_messages(db_session, SESSION, turns=2)

    assert [m.content for m in messages] == ["pregunta 3", "respuesta 3", "pregunta 4", "respuesta 4"]


def test_recent_messages_con_cero_turnos_o_negativo(db_session: Session) -> None:
    assert recent_messages(db_session, SESSION, turns=0) == []
    with pytest.raises(ValueError):
        recent_messages(db_session, SESSION, turns=-1)


def test_last_shown_products_devuelve_ids_y_nombres_de_la_ultima_respuesta(db_session: Session) -> None:
    make_product(db_session, "MN-HEA-0003", name="Aether Calm ANC")
    make_product(db_session, "MN-HEA-0011", name="NovaTech Voice Pro")
    db_session.commit()
    save_assistant_message(db_session, SESSION, "vieja", "run_1", {"recommended_product_ids": ["MN-HEA-0011"]})
    save_assistant_message(
        db_session, SESSION, "nueva", "run_2", {"recommended_product_ids": ["MN-HEA-0003", "MN-XXX-9999"], "compare_product_ids": ["MN-HEA-0011", "MN-HEA-0003"]}
    )

    shown = last_shown_products(db_session, SESSION)

    assert shown == [("MN-HEA-0003", "Aether Calm ANC"), ("MN-HEA-0011", "NovaTech Voice Pro")]


def test_last_shown_products_sin_historial(db_session: Session) -> None:
    assert last_shown_products(db_session, SESSION) == []


def test_no_acepta_session_vacia(db_session: Session) -> None:
    with pytest.raises(ValueError):
        save_user_message(db_session, " ", "hola")
