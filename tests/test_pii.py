import json
from pathlib import Path

import pytest

from agente.ciclo import ciclo
from agente.cliente import ClienteFalso, bloque_texto, paso
from agente.config import DIR_GRABACIONES
from agente.contexto.armado import armar_request
from agente.herramientas import ejecutar_pendiente
from agente.ingesta.pii import ErrorPII, encontrar_pii
from agente.tipos import Perfil, Tarea
from agente.trazas import Ctx, Trazas


@pytest.mark.parametrize("texto", ["12.345.678-9", "12345678-K", "9.876.543-2", "RUT: 7654321-k"])
def test_detecta_rut(texto):
    assert ("RUT", ) == tuple({t for t, _ in encontrar_pii(texto)})


@pytest.mark.parametrize("texto", ["Presupuesto $95.000.000", "partida 4.2.1", "plazo 120 días",
                                   "monto 1.234.567,50", "IVA 19%"])
def test_no_confunde_montos_con_rut(texto):
    assert encontrar_pii(texto) == []


def test_detecta_correo_y_telefono():
    tipos = {t for t, _ in encontrar_pii("escribir a obras@ejemplo.cl o al +56 9 1234 5678")}
    assert tipos == {"EMAIL", "TELEFONO"}


def test_mensaje_de_error_no_repite_el_dato():
    err = ErrorPII(encontrar_pii("12.345.678-9"))
    assert "12.345.678-9" not in str(err)


def _correr(perfil):
    req = armar_request(Tarea(caso_id="C01", modo="ofertante", descripcion="caso"), perfil)
    cliente = ClienteFalso([paso([bloque_texto("Listo.")], "end_turn")])
    ciclo(cliente, system=req["system"], herramientas=req["tools"], mensajes=req["messages"],
          ejecutar=ejecutar_pendiente, ctx=Ctx("C01", "F3", "A"), trazas=Trazas(),
          esfuerzo="medium", max_iter=2, max_tokens=1000)
    return cliente


def test_request_limpio_pasa_y_no_lleva_rut():
    perfil = Perfil(modo="ofertante", razon_social="Constructora Sintética SpA",
                    capital_uf=1000, registros=[], experiencia=[])
    cliente = _correr(perfil)
    assert len(cliente.pedidos) == 1
    assert encontrar_pii(json.dumps(cliente.pedidos, ensure_ascii=False)) == []


def test_rut_sembrado_nunca_llega_al_request():
    perfil = Perfil(modo="ofertante", razon_social="Constructora 76.543.210-K SpA",
                    capital_uf=1000, registros=[], experiencia=[])
    with pytest.raises(ErrorPII):
        cliente = _correr(perfil)


@pytest.mark.parametrize("ruta", sorted(Path(DIR_GRABACIONES).glob("**/*.json")) or [None])
def test_grabaciones_del_repo_sin_datos_personales(ruta):
    if ruta is None:
        pytest.skip("Aún no hay grabaciones")
    assert encontrar_pii(ruta.read_text(encoding="utf-8")) == []
