import base64, io, json, sys
import os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "functions"))
from PIL import Image
import web_ia as w, formulario_web as fw

def jpeg_b64():
    b = io.BytesIO(); Image.new("RGB", (2000, 1500), (200, 100, 50)).save(b, "JPEG"); return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()

class Repo:
    def __init__(s): s.creados=[]; s.fotos=[]; s.avisos=[]
    def contar_envio(s,*a): return True
    def subir_foto(s, ruta, jpeg): s.fotos.append(ruta); return "https://x/"+ruta
    def crear(s, data): s.creados.append(data); return "ID1"
    def avisar(s,t,x): s.avisos.append((t,x))
    def tarifas(s): return {}
    def limitar(s,*a): return True

def test_origenes():
    assert w.origen_permitido("https://mudanzasdelsur.es")
    assert w.origen_permitido("https://mudanzas-del-sur--prueba-ab12cd.web.app")
    assert not w.origen_permitido("https://evil.com")
    assert not w.origen_permitido("https://mudanzas-del-sur--x.web.app.evil.com")
    assert not w.origen_permitido("")

def test_chat_sin_clave_fallback():
    r = w.chat({"message": "hola"}, "")
    assert r["ok"] is False and "WhatsApp" in r["reply"]

def test_chat_historial():
    vistos = {}
    def gem(models, contents, clave, system=None, config=None, **k):
        vistos["c"] = contents; vistos["s"] = system; return "¡Hola! Usa la calculadora."
    r = w.chat({"message": "cuánto cuesta", "history": [{"role":"model","text":"hola"},{"role":"user","text":"a"},{"role":"model","text":"b"}]}, "K", gem=gem)
    assert r["ok"] and r["reply"].startswith("¡Hola")
    assert vistos["c"][0]["role"] == "user" and vistos["c"][-1]["parts"][0]["text"] == "cuánto cuesta"
    assert "NUNCA des precios" in vistos["s"]

def test_gemini_cae_al_siguiente_modelo():
    import urllib.error
    llamadas = []
    def post(url, body, headers, timeout):
        llamadas.append(url)
        if "m1" in url: raise urllib.error.HTTPError(url, 404, "x", {}, None)
        assert headers["x-goog-api-key"] == "K"
        return {"candidates": [{"content": {"parts": [{"text": "pensando", "thought": True}, {"text": "ok"}]}}]}
    assert w.gemini(["m1", "m2"], [], "K", post=post) == "ok"
    assert len(llamadas) == 2

def test_gemini_reintenta_sin_thinking():
    import urllib.error
    cuerpos = []
    def post(url, body, headers, timeout):
        cuerpos.append(json.loads(json.dumps(body)))
        if "thinkingConfig" in body["generationConfig"]: raise urllib.error.HTTPError(url, 400, "x", {}, None)
        return {"candidates": [{"content": {"parts": [{"text": "vale"}]}}]}
    assert w.gemini(["m"], [], "K", config={"thinkingConfig": {"thinkingLevel": "minimal"}}, post=post) == "vale"
    assert len(cuerpos) == 2

def test_fotos_valida_salida_ia():
    salida = json.dumps({"items": [{"nombre": "sofá 3 plazas", "categoria": "sofa", "cantidad": 1},
                                   {"nombre": "cosa rara", "categoria": "nave", "cantidad": 99},
                                   {"nombre": "", "categoria": "cama"}],
                         "cajas": "12", "fragil": True, "especiales": ["piano", "ovni"]})
    gem = lambda *a, **k: "```json\n" + salida + "\n```"
    r = w.fotos({"fotos": [jpeg_b64()]}, "K", gem=gem)
    assert r["ok"] and r["fotos"] == 1
    assert r["items"][0]["categoria"] == "sofa"
    assert r["items"][1]["categoria"] == "otro" and r["items"][1]["cantidad"] == 30
    assert len(r["items"]) == 2 and r["cajas"] == 12 and r["especiales"] == ["piano"]

def test_fotos_ia_caida():
    def gem(*a, **k): raise w.WebError(503, "x")
    r = w.fotos({"fotos": [jpeg_b64()]}, "K", gem=gem)
    assert r["ok"] is False and r["fallback"]

def base():
    return {"nombre": "Lucía", "telefono": "600 111 222", "email": "lucia@example.com", "consentimiento": True, "t": 90000,
            "tipo": "casa", "casa": "2", "items": [{"categoria": "sofa", "nombre": "sofá", "cantidad": 1}, {"categoria": "armario4", "nombre": "armario 4p", "cantidad": 2}, {"categoria": "bicicleta", "nombre": "bici", "cantidad": 1}],
            "origen": {"calle": "C/ Concepción 1", "poblacion": "Huelva", "lat": 37.257, "lng": -6.95, "piso": "3", "ascensor": "no", "camion_m": 60},
            "destino": {"calle": "Av. Andalucía 5", "poblacion": "Aljaraque", "lat": 37.27, "lng": -7.02, "piso": "bajo", "ascensor": "", "camion_m": 5},
            "desmontaje": "si", "embalaje": "fragil", "fotos": [jpeg_b64()]}

def test_estimar_guarda_solicitud_y_rango():
    repo = Repo()
    r = w.estimar(base(), "1.2.3.4", repo, {}, ruta=lambda p: [3.0, 12.0, 10.0])
    assert r["ok"] and r["id"] == "ID1"
    e = r["estudio"]; assert e["min"] < e["max"] and "camión" in e["vehiculo"]
    assert "supuestos" not in e and "resultado" not in json.dumps(e)   # nada interno al cliente
    d = repo.creados[0]
    assert d["source"] == "web" and d["createdBy"] == "Calculadora web" and d["stage"] == "solicitud"
    mp = d["motorProposal"]                     # la propuesta del motor va guardada desde el principio
    assert mp["by"] == "Motor" and e["min"] <= mp["price"] <= e["max"] and "proposal" not in d
    assert mp["rutas"]["legs"][1] == {"km": 12.0, "min": 12.0}
    assert d["webEstimate"]["min"] == e["min"]
    assert d["originAccess"] == {"parking": "100"} and d["destinAccess"] == {"parking": "puerta"}
    assert d["inventory"]["muebles"] == {"sofá": 1, "armarios de 4 puertas": 2, "bicicleta": 1}   # la bici ya tiene contador propio
    assert "bici" not in d["inventory"].get("otros", "")
    assert "🧮 Calculadora web" in d["notes"] and "calculadora de la web" in d["notes"]
    assert d["email"] == "lucia@example.com" and len(d["photos"]) == 1
    assert "Desmontaje y montaje" in d["services"]

def test_estimar_punto_del_mapa_busca_la_direccion():
    repo = Repo(); b = base()
    b["origen"]["calle"], b["origen"]["poblacion"] = "Punto marcado en el mapa", ""
    b["destino"]["calle"] = ""
    vistos = []
    def direccion(xy):
        vistos.append(xy)
        return ("Calle San Sebastián 4", "Huelva") if len(vistos) == 1 else None
    r = w.estimar(b, "1.2.3.4", repo, {}, ruta=lambda p: [3.0, 12.0, 10.0], direccion=direccion)
    d = repo.creados[0]
    assert r["ok"] and vistos == [(37.257, -6.95), (37.27, -7.02)]
    assert d["originAddress"].startswith("Calle San Sebastián 4") and "Huelva" in d["originAddress"]
    assert "Punto en el mapa (37.27000, -7.02000)" in d["destinAddress"]   # sin respuesta: quedan las coordenadas

def test_estimar_con_calle_no_busca_direccion():
    def direccion(xy): raise AssertionError("no debería buscar")
    r = w.estimar(base(), "1.2.3.4", Repo(), {}, ruta=lambda p: [3.0, 12.0, 10.0], direccion=direccion)
    assert r["ok"]

def test_estimar_km_aprox_si_falla_ruta():
    repo = Repo()
    def ruta(p): raise OSError("sin red")
    r = w.estimar(base(), "1.2.3.4", repo, {}, ruta=ruta)
    assert r["ok"] and "Km aproximados" in repo.creados[0]["notes"]

def test_estimar_validaciones():
    repo = Repo()
    for cambio, txt in (({"consentimiento": False}, "privacidad"), ({"email": "x"}, "email"),
                        ({"origen": {"calle": "x"}}, "mapa"), ({"telefono": "12"}, "teléfono")):
        try:
            w.estimar({**base(), **cambio}, "1", repo, {}, ruta=lambda p: [1, 1, 1]); assert False, cambio
        except w.WebError as e:
            assert txt in e.mensaje, (cambio, e.mensaje)
    assert repo.creados == []

def test_estimar_bot():
    repo = Repo()
    assert w.estimar({**base(), "web": "spam", "t": 6000}, "1", repo, {}, ruta=lambda p: [1, 1, 1]) == {"ok": True}
    r = w.estimar({**base(), "t": 100}, "1", repo, {}, ruta=lambda p: [1, 1, 1])
    assert r == {"ok": True} and repo.creados == []

def test_estimar_autorrelleno_del_navegador_no_pierde_al_cliente():
    # Chrome rellena el campo trampa (está fuera de la pantalla) a clientes reales que tardan minutos
    repo = Repo()
    r = w.estimar({**base(), "web": "Alberto Gomez Mora"}, "1", repo, {}, ruta=lambda p: [3.0, 12.0, 10.0])
    assert r["ok"] and r["estudio"]["min"] > 0
    assert "anti-bots venía relleno" in repo.creados[0]["notes"]

def test_contacto_autorrelleno_se_guarda_con_aviso():
    repo = Repo()
    w.contacto({"nombre": "Ana", "telefono": "600111222", "email": "a@b.es", "t": 60000, "web": "x", "mensaje": "hola"}, "1", repo)
    assert len(repo.creados) == 1 and "anti-bots" in repo.creados[0]["notes"]
    w.contacto({"nombre": "Bot", "telefono": "600111222", "email": "a@b.es", "t": 5000, "web": "x", "mensaje": "hola"}, "2", repo)
    assert len(repo.creados) == 1

def test_estimar_lejos_sin_precio():
    repo = Repo()
    r = w.estimar(base(), "1", repo, {}, ruta=lambda p: [3.0, 620.0, 630.0])
    assert r["estudio"]["sin_precio"] and "min" not in r["estudio"]
    assert "sin precio" in repo.creados[0]["notes"]

def test_contacto():
    repo = Repo()
    r = w.contacto({"nombre": "Pepe", "telefono": "655443322", "mensaje": "Hola", "ruta": "Huelva - Sevilla", "t": 9000}, "1", repo)
    assert r["ok"] and "Ruta: Huelva - Sevilla" in repo.creados[0]["notes"] and "contacto de la web" in repo.creados[0]["notes"]

def test_formulario_sigue_igual():
    repo = Repo()
    fw.procesar({"nombre": "Ana", "telefono": "600000000", "t": 9000}, "1", repo)
    assert repo.creados[0]["createdBy"] == "Formulario web" and "formulario web" in repo.creados[0]["notes"]

def test_fotos_prueba_siguiente_modelo_si_json_roto():
    llamadas = []
    def gem(modelos, *a, **k):
        llamadas.append(modelos[0])
        return '{"items": [{"nombre": "sofá"' if len(llamadas) == 1 else '{"items": [{"nombre": "sofá", "categoria": "sofa", "cantidad": 1}]}'
    r = w.fotos({"fotos": [jpeg_b64()]}, "K", gem=gem)
    assert r["ok"] and len(llamadas) == 2 and r["items"][0]["categoria"] == "sofa"

def test_gemini_guarda_motivos():
    import urllib.error
    motivos = []
    def post(url, body, headers, timeout):
        if "m1" in url: raise urllib.error.HTTPError(url, 429, "x", {}, None)
        return {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}]}
    try:
        w.gemini(["m1", "m2"], [], "K", post=post, motivos=motivos); assert False
    except w.WebError:
        pass
    assert motivos[0].startswith("m1: HTTP 429") and "MAX_TOKENS" in motivos[1]

def test_asistente_sin_nombres():
    from web_conocimiento import CONOCIMIENTO
    for n in ("Alberto", "Cristian"):
        assert n not in CONOCIMIENTO


def test_formulario_detalles_pies_de_foto_y_entrega():
    """El caso de Virginia: somieres, medidas de los sofás, qué sale en cada foto y entrega que puede esperar."""
    repo = Repo()
    body = {"nombre": "Virginia", "telefono": "600000000", "t": 9000, "servicios": ["porte"],
            "origen": {"poblacion": "Nuevo Portil", "piso": "bajo", "aparcamiento": "puerta"},
            "destino": {"poblacion": "Madrid", "piso": "3", "ascensor": "si"},
            "inventario": {"muebles": {"sofas": 5, "somieres": 5, "jardin": 4},
                           "detalles": {"sofas": "3 de 160 cm y 2 de 120 cm", "somieres": "90 × 190, sin colchón", "camas": "no marcado"}},
            "entrega": "espera",
            "fotos": [{"data": jpeg_b64(), "nota": "los 3 sofás del salón"}, jpeg_b64()]}
    r = fw.procesar(body, "1", repo)
    d = repo.creados[0]
    assert r["ok"] and r["fotos"] == 2
    assert d["inventory"]["muebles"] == {"sofás": 5, "somieres o bases con patas": 5, "muebles de jardín o terraza": 4}
    assert d["inventory"]["detalles"] == {"sofás": "3 de 160 cm y 2 de 120 cm", "somieres o bases con patas": "90 × 190, sin colchón"}
    assert "5 sofás (3 de 160 cm y 2 de 120 cm)" in d["notes"]
    assert "🚚 Entrega: puede esperar unos días" in d["notes"] and d["inventory"]["entrega"] == "puede esperar unos días"
    assert d["photos"][0]["caption"] == "los 3 sofás del salón" and "caption" not in d["photos"][1]
    assert "1) los 3 sofás del salón" in d["notes"]
    assert "possibleDuplicateOf" not in d


def test_formulario_avisa_de_posible_repetida():
    class R(Repo):
        def reciente_mismo_telefono(s, tel, desde):
            assert tel == "600 000 000"
            return {"id": "PREV", "nombre": "Virginia", "fecha": "el 21/10"}
    repo = R()
    fw.procesar({"nombre": "Virginia", "telefono": "600000000", "t": 9000}, "1", repo)
    d = repo.creados[0]
    assert d["possibleDuplicateOf"] == "PREV" and d["notes"].startswith("⚠️ PUEDE ESTAR REPETIDA") and "el 21/10" in d["notes"]


def test_formulario_sigue_si_falla_buscar_repetidas():
    class R(Repo):
        def reciente_mismo_telefono(s, *a): raise RuntimeError("sin red")
    repo = R()
    assert fw.procesar({"nombre": "Ana", "telefono": "600000000", "t": 9000}, "1", repo)["ok"]
    assert "possibleDuplicateOf" not in repo.creados[0]


def test_formulario_guarda_claves_para_el_motor():
    repo = Repo()
    body = {"nombre": "Ana", "telefono": "600000000", "t": 9000, "servicios": ["mudanza"], "comentario": "ojo con la vitrina",
            "origen": {"poblacion": "Huelva", "piso": "2", "ascensor": "no", "aparcamiento": "30"},
            "destino": {"poblacion": "Aljaraque", "piso": "bajo"},
            "inventario": {"casa": "2", "muebles": {"sofas": 2, "armario4": 1, "inventado": 3}, "desmontaje": "si",
                           "embalaje": "todo", "cajas": "60", "especiales": ["piano", "x"]}}
    fw.procesar(body, "1", repo)
    k = repo.creados[0]["formKeys"]
    assert k == {"casa": "2", "muebles": {"sofas": 2, "armario4": 1}, "desmontaje": "si", "embalaje": "todo",
                 "cajas": "60", "especiales": ["piano"], "origin_piso": "2", "destin_piso": "bajo",
                 "comentario": "ojo con la vitrina", "entrega": None}      # el texto, para que lo lea la IA
    import motor
    e, _ = motor.entrada_desde_solicitud(repo.creados[0])
    assert e["tipo"] == "casa" and e["items"] == {"sofa": 2, "armario4": 1} and e["origen"]["piso"] == 2
    assert e["comentario"] is True
    assert e["origen"]["ascensor"] is False and e["comentario"] is True


def _calc(tipo, casa, items, ruta=lambda p: [(8.0, 10.0), (4.0, 6.0), (8.0, 10.0)]):
    b = {**base(), "tipo": tipo, "casa": casa, "items": items, "fotos": [],
         "desmontaje": "si", "embalaje": "yo"}
    b["origen"] = {**b["origen"], "piso": "bajo", "camion_m": 0}
    b["destino"] = {**b["destino"], "piso": "bajo", "camion_m": 0}
    repo = Repo()
    return w.estimar(b, "1", repo, {}, ruta=ruta), repo

def test_calculadora_y_app_dan_lo_mismo():
    # El caso de Alberto: casa de 1 dormitorio con solo cama, sofá y tele
    r, repo = _calc("casa", "1", [{"categoria": "cama", "nombre": "cama", "cantidad": 1},
                                  {"categoria": "sofa", "nombre": "sofá", "cantidad": 1},
                                  {"categoria": "televisor", "nombre": "tele", "cantidad": 1}])
    e, mp = r["estudio"], repo.creados[0]["motorProposal"]
    # Solo cuenta lo marcado (cama 1,5 + sofá 1,5 + tele 0,3), no el tamaño de la casa
    assert e["m3"] == 3.3 and e["personas"] == 2 == mp["detalle"]["personas"]
    assert e["min"] <= mp["price"] <= e["max"]
    assert "2 personas" in repo.creados[0]["notes"]
    assert any(m.startswith("Solo se presupuesta lo marcado") for m in mp["motivos"])
    # Al cliente, solo los km entre casas (4); el día completo (36) queda para la app
    assert e["km"] == 4 and "4 km entre casas (36 km el día completo)" in repo.creados[0]["notes"]

def test_calculadora_porte_pequeno_dos_personas_y_furgoneta():
    r, _ = _calc("porte", None, [{"categoria": "cama", "nombre": "cama", "cantidad": 1},
                                 {"categoria": "sofa", "nombre": "sofá", "cantidad": 1},
                                 {"categoria": "televisor", "nombre": "tele", "cantidad": 1}])
    e = r["estudio"]
    assert e["personas"] == 2 and e["m3"] < 6 and "furgoneta" in e["vehiculo"]

def test_motor_no_recalcula_lo_que_ya_trae_la_calculadora():
    import motor_app
    assert motor_app.debe_calcular(None, {"stage": "solicitud", "motorProposal": {"price": 300}}) is False
    assert motor_app.debe_calcular(None, {"stage": "solicitud"}) is True


def test_maximo_dos_solicitudes_al_dia_por_telefono():
    class R(Repo):
        def solicitudes_telefono(s, tel, desde): return sum(1 for c in s.creados if c["phone"] == tel)
    repo = R()
    body = {"nombre": "Juan", "telefono": "600123123", "t": 9000, "mensaje": "un sofá"}
    w.contacto(body, "1", repo); w.contacto({**body, "mensaje": "otra"}, "2", repo)
    try:
        w.contacto({**body, "mensaje": "y otra"}, "3", repo); assert False
    except w.WebError as e:
        assert e.status == 429 and "WhatsApp" in e.mensaje
    assert len(repo.creados) == 2
    w.contacto({**body, "telefono": "600999888"}, "4", repo)   # otra persona sí puede
    assert len(repo.creados) == 3


def test_maximo_dos_solicitudes_al_dia_por_ip():
    class R(Repo):
        def __init__(s): super().__init__(); s.n = {}
        def contar_envio(s, huella, periodo, dia, lim_ip, lim_dia):
            assert lim_ip == 2 and periodo == dia
            if s.n.get(huella, 0) >= lim_ip: return False
            s.n[huella] = s.n.get(huella, 0) + 1; return True
    repo = R()
    for i, tel in enumerate(("600000001", "600000002", "600000003")):
        try:
            w.contacto({"nombre": "Juan", "telefono": tel, "t": 9000, "servicios": ["porte"]}, "5.5.5.5", repo)
        except w.WebError as e:
            assert i == 2 and e.status == 429
    assert len(repo.creados) == 2


def test_contacto_guarda_fotos():
    import base64, io
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (40, 30), "red").save(b, "JPEG")
    foto = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
    repo = Repo()
    w.contacto({"nombre": "Ana", "telefono": "600111333", "t": 9000, "fotos": [foto] * 8}, "1", repo)
    assert len(repo.creados[0]["photos"]) == 6 and len(repo.fotos) == 6
