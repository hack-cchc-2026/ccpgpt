import pytest

from agente.verificacion.citas import cita_en_texto, verificar_cita
from agente.verificacion.numeros import huerfanos, valores

PAGINA = ("4.2.1 Hormigón G25 losa de tablero. El volumen total de hormigón G25 para la partida\n"
          "4.2.1 es de 150 m3, incluido el hormigón de pasillos.")


def test_cita_exacta_con_salto_de_linea():
    assert cita_en_texto(PAGINA, "El volumen total de hormigón G25 para la partida 4.2.1 es de 150 m3")


def test_cita_con_diferencias_menores():
    assert cita_en_texto(PAGINA, "el volumen total de hormigon G25 para la partida 4.2.1 es de 150 m3")


def test_cita_inventada_se_rechaza():
    assert not cita_en_texto(PAGINA, "El volumen total de hormigón G25 es de 120 m3 según planos")


def test_cita_corta_no_prueba_nada():
    assert not cita_en_texto(PAGINA, "150 m3")


def test_cita_en_pagina_vecina_se_corrige():
    paginas = {1: "nada que ver aquí con el tema", 2: PAGINA, 3: "otra cosa distinta"}
    assert verificar_cita(paginas.get, 3, 3, "volumen total de hormigón G25 para la partida") == 2
    assert verificar_cita(paginas.get, 3, 1, "no existe este texto en ninguna página") is None


def test_cita_que_cruza_el_salto_de_pagina():
    paginas = {1: "La losa tendrá un espesor", 2: "de 20 cm en toda su extensión."}
    assert verificar_cita(paginas.get, 2, 2, "La losa tendrá un espesor de 20 cm") == 1


@pytest.mark.parametrize("texto,esperado", [
    ("$450.000.000", {"450000000"}), ("85,5 m3", {"85.5"}), ("85.50 m3", {"85.5"}),
    ("12,5%", {"12.5"}), ("partida 4.2.1", {"codigo:4.2.1"}), ("18.000 kg", {"18000"}),
])
def test_valores_formato_chileno(texto, esperado):
    assert valores(texto) == esperado


def test_huerfanos():
    cita = "es de 150 m3"
    calculo = '{"codigo": "4.2.1", "cantidad": "120"}'
    assert huerfanos("El itemizado dice 120 m3 y las EETT 150 m3 en 4.2.1", [cita, calculo]) == []
    assert huerfanos("Faltan 30 m3, un 25% más", [cita, calculo]) == ["25", "30"]
    assert huerfanos("Hay 2 documentos en conflicto", []) == []


def test_cita_parecida_con_cifra_cambiada_no_pasa():
    pagina = "La losa tendrá un espesor de 20 cm en toda su extensión. Hormigón G25."
    assert cita_en_texto(pagina, "La losa tendrá un espesor de 20 cm en toda su")
    assert cita_en_texto(pagina, "La losa tendra un espesor de 20 cm en toda  su")   # tilde y espacio
    assert not cita_en_texto(pagina, "La losa tendrá un espesor de 25 cm en toda su")
    assert not cita_en_texto(pagina, "La losa tendrá un espesor de 200 cm en toda su")
    assert not cita_en_texto("partida 4.2.1 es de 150 m3 de hormigón G25",
                             "partida 4.2.1 es de 180 m3 de hormigón G25")


def test_verificar_cita_memoiza_lecturas_de_pagina():
    llamadas = []
    paginas = {1: "inicio", 2: "medio", 3: "final"}

    def leer(p):
        llamadas.append(p)
        return paginas.get(p)

    assert verificar_cita(leer, 3, 2, "texto que no existe en ningun lado") is None
    assert len(llamadas) == 3  # antes hacía 7 lecturas para 3 páginas
