import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "functions"))
import factura_cliente as fc

TOKEN = "abcdefghijklmnopqrstuvwx"
F = {"token": TOKEN, "estado": "emitida", "tipo": "completa", "serie": "F", "numero": "F-2027-0001", "fechaExpedicion": "2027-01-10",
     "emisor": {"nombre": "Alberto", "nif": "12345678Z", "direccion": "C/ Uno"},
     "cliente": {"nombre": "Ana", "nif": "00000000T", "direccion": "C/ Dos", "telefono": "600112233", "email": "a@b.es"},
     "lineas": [{"concepto": "Mudanza", "cantidad": 1, "precio": 500, "ivaPct": 21, "otro": 1}],
     "base": 500, "iva": 105, "total": 605, "cobrado": 200, "registro": {"huella": "X"}, "creadoPor": "alberto@x"}


class Repo:
    def __init__(s, f): s.f = f
    def buscar(s, t): return s.f if t == TOKEN else None


def test_ver_devuelve_solo_lo_impreso():
    out = fc.accion("ver", {"token": TOKEN}, Repo(F))["factura"]
    assert out["numero"] == "F-2027-0001" and out["pendiente"] == 405
    assert out["cliente"] == {"nombre": "Ana", "nif": "00000000T", "direccion": "C/ Dos"}
    assert "registro" not in out and "creadoPor" not in out and "token" not in out
    assert out["lineas"] == [{"concepto": "Mudanza", "cantidad": 1, "precio": 500, "ivaPct": 21}]


@pytest.mark.parametrize("token,f", [("corto", F), ("zzzzzzzzzzzzzzzzzzzzzzzz", F), (TOKEN, {**F, "estado": "borrador"})])
def test_enlaces_no_validos(token, f):
    with pytest.raises(fc.ErrorCliente) as e:
        fc.accion("ver", {"token": token}, Repo(f))
    assert e.value.status == 404
