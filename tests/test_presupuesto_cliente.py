import base64, io, os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "functions"))
from PIL import Image, ImageDraw
import presupuesto_cliente as pc

AHORA = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
TOKEN = "abcdefghijklmnopqrstuvwx"


def firma_png(vacia=False):
    im = Image.new("RGBA", (600, 200), (255, 255, 255, 0))
    if not vacia:
        d = ImageDraw.Draw(im)
        for i in range(0, 560, 7):
            d.line([(20 + i, 100 + (i * 37) % 80 - 40), (27 + i, 100 + ((i + 7) * 53) % 80 - 40)], fill=(0, 0, 0, 255), width=3)
    b = io.BytesIO(); im.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


class Repo:
    def __init__(s, p):
        s.p = {"token": TOKEN, "numero": "P-2026-0001", "version": 1, "estado": "enviado", "validoHasta": "2026-12-20",
               "cliente": {"nombre": "Ana", "telefono": "600112233"}, "precio": 500, "total": 605, "margen": 99,
               "clienteId": "c1", "trabajoId": "t1", **p}
        s.cambios = []; s.firmas = []; s.aceptados = []; s.avisos = []
    def buscar(s, token): return ("P1", s.p) if token == TOKEN else None
    def actualizar(s, pid, d): s.cambios.append(d); s.p = {**s.p, **d}
    def guardar_firma(s, pid, png): s.firmas.append(png); return f"firmas/{pid}.png"
    def al_aceptar(s, p, doc, ahora): s.aceptados.append(doc)
    def avisar(s, p, que): s.avisos.append(que)


def test_ver_marca_visto_y_oculta_datos_internos():
    r = Repo({})
    out = pc.accion("ver", {"token": TOKEN}, r, AHORA)
    assert out["presupuesto"]["estado"] == "visto"
    assert "margen" not in out["presupuesto"] and "token" not in out["presupuesto"]
    assert out["presupuesto"]["cliente"] == {"nombre": "Ana"}
    assert r.cambios[0]["estado"] == "visto"


def test_token_invalido():
    for t in ["", "corto", "x" * 30]:
        try:
            pc.accion("ver", {"token": t}, Repo({}), AHORA); assert False
        except pc.ErrorCliente as e:
            assert e.status == 404


def test_caducado_no_se_acepta():
    r = Repo({"validoHasta": "2026-12-01"})
    assert pc.accion("ver", {"token": TOKEN}, r, AHORA)["presupuesto"]["estado"] == "caducado"
    try:
        pc.accion("aceptar", {"token": TOKEN}, r, AHORA); assert False
    except pc.ErrorCliente as e:
        assert e.status == 409


def test_aceptar_valida_y_guarda():
    r = Repo({})
    base = {"token": TOKEN, "nombre": "Ana Ruiz", "documento": "12345678Z", "acepto": True, "firma": firma_png()}
    for malo, campo in [({"documento": "12345678A"}, "DNI"), ({"acepto": False}, "condiciones"),
                        ({"firma": firma_png(vacia=True)}, "Firma"), ({"nombre": "A"}, "nombre")]:
        try:
            pc.accion("aceptar", {**base, **malo}, r, AHORA); assert False
        except pc.ErrorCliente as e:
            assert e.status == 400 and campo.lower() in e.mensaje.lower()
    out = pc.accion("aceptar", base, r, AHORA, ip="1.2.3.4")
    assert out["ok"] and r.p["estado"] == "aceptado"
    a = r.p["aceptacion"]
    assert a["documento"] == "12345678Z" and a["firmaPath"] == "firmas/P1.png" and len(a["huella"]) == 64
    assert a["ip"] != "1.2.3.4"  # no se guarda la IP en claro
    assert r.aceptados == ["12345678Z"] and r.avisos == ["aceptado"]
    assert "documento" not in out["presupuesto"]["aceptacion"]
    try:
        pc.accion("aceptar", base, r, AHORA); assert False
    except pc.ErrorCliente as e:
        assert e.status == 409


def test_rechazar_y_sustituido():
    r = Repo({})
    pc.accion("rechazar", {"token": TOKEN, "motivo": "caro"}, r, AHORA)
    assert r.p["estado"] == "rechazado" and r.p["rechazo"]["motivo"] == "caro"
    try:
        pc.accion("ver", {"token": TOKEN}, Repo({"estado": "sustituido"}), AHORA); assert False
    except pc.ErrorCliente as e:
        assert e.status == 410


def test_documentos():
    assert pc.documento_valido("12345678Z") and pc.documento_valido("x1234567l") and pc.documento_valido("B21123456")
    assert not pc.documento_valido("12345678A") and not pc.documento_valido("")
