"""
Página pública de aceptación de presupuestos del CRM (mudanzasdelsur.es/aceptar/?t=…).

El CRM de escritorio guarda cada presupuesto en `presupuestos_crm` con un `token`
aleatorio. El cliente abre el enlace, ve el presupuesto y lo acepta con su nombre,
DNI/NIE y firma, o lo rechaza. Esta función es lo único que lee y escribe por él:
la colección sigue cerrada al público en las reglas.

Acciones (POST JSON a /presupuesto_cliente/<accion>):
  ver       {token}                                     → datos públicos del presupuesto
  aceptar   {token, nombre, documento, firma, acepto}   → firma y acepta
  rechazar  {token, motivo}                             → lo marca rechazado
"""
import base64
import hashlib
import json
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import formulario_web as fw
from web_ia import origen_permitido

COLECCION = "presupuestos_crm"
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
LETRAS_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"
MAX_FIRMA = 300_000  # bytes de la imagen de la firma (PNG)
ESTADOS_ABIERTOS = {"enviado", "visto"}

# Lo que el cliente puede ver del presupuesto (nada de márgenes, motor ni notas internas)
CAMPOS_PUBLICOS = ("numero", "version", "estado", "cliente", "origen", "destino", "fechaDeseada", "servicio",
                   "incluidos", "noIncluidos", "precio", "ivaPct", "iva", "total", "senalPct", "senal",
                   "validoHasta", "notasCliente", "condiciones", "pago", "aceptacion", "creadoEn", "enviadoEn")


class ErrorCliente(Exception):
    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


def documento_valido(doc):
    d = re.sub(r"[\s-]", "", (doc or "").upper())
    m = re.match(r"^(\d{8})([A-Z])$", d)
    if m:
        return LETRAS_DNI[int(m.group(1)) % 23] == m.group(2)
    m = re.match(r"^([XYZ])(\d{7})([A-Z])$", d)
    if m:
        return LETRAS_DNI[int(str("XYZ".index(m.group(1))) + m.group(2)) % 23] == m.group(3)
    return bool(re.match(r"^[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]$", d))


def limpiar_documento(doc):
    return re.sub(r"[\s-]", "", (doc or "").upper())


def caducado(p, hoy):
    v = p.get("validoHasta") or ""
    return bool(v) and v < hoy


def publico(p, hoy):
    out = {k: p.get(k) for k in CAMPOS_PUBLICOS if p.get(k) is not None}
    cli = p.get("cliente") or {}
    out["cliente"] = {"nombre": cli.get("nombre", "")}  # ni teléfono ni correo
    if out.get("aceptacion"):
        a = out["aceptacion"]
        out["aceptacion"] = {"nombre": a.get("nombre"), "aceptadoEn": a.get("aceptadoEn")}
    if p.get("estado") in ESTADOS_ABIERTOS and caducado(p, hoy):
        out["estado"] = "caducado"
    return out


def decodificar_firma(dato):
    """La firma llega como data:image/png;base64,…; devuelve los bytes del PNG."""
    if not isinstance(dato, str) or not dato.startswith("data:image/png;base64,"):
        raise ErrorCliente(400, "Falta la firma.")
    try:
        crudo = base64.b64decode(dato.split(",", 1)[1], validate=True)
    except Exception:  # noqa: BLE001
        raise ErrorCliente(400, "La firma no se ha podido leer. Vuelve a firmar.")
    if len(crudo) > MAX_FIRMA or not crudo.startswith(b"\x89PNG"):
        raise ErrorCliente(400, "La firma no se ha podido leer. Vuelve a firmar.")
    if trazo_px(crudo) < 150:
        raise ErrorCliente(400, "Firma con el dedo o el ratón en el recuadro.")
    return crudo


def trazo_px(png):
    """Cuántos píxeles pintados tiene la firma (para no aceptar un recuadro en blanco)."""
    import io
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(png))
        im.thumbnail((800, 400))
        im = im.convert("RGBA")
    except Exception:  # noqa: BLE001
        raise ErrorCliente(400, "La firma no se ha podido leer. Vuelve a firmar.")
    return sum(1 for r, g, b, a in im.getdata() if a > 40 and (r + g + b) < 600)


def huella_texto(p):
    """Resumen de lo que se acepta, para poder demostrar qué versión se firmó."""
    clave = {k: p.get(k) for k in ("numero", "version", "incluidos", "noIncluidos", "precio", "ivaPct", "total",
                                     "senal", "validoHasta", "condiciones", "origen", "destino", "fechaDeseada")}
    return hashlib.sha256(json.dumps(clave, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def accion(nombre_accion, body, repo, ahora, ip="", agente=""):
    token = (body or {}).get("token") or ""
    if not TOKEN_RE.match(token):
        raise ErrorCliente(404, "Este enlace no es válido.")
    encontrado = repo.buscar(token)
    if not encontrado:
        raise ErrorCliente(404, "Este enlace no es válido o el presupuesto ya no está disponible.")
    pid, p = encontrado
    hoy = ahora.astimezone(ZoneInfo("Europe/Madrid")).date().isoformat()
    estado = p.get("estado")

    if nombre_accion == "ver":
        if estado == "enviado":
            repo.actualizar(pid, {"estado": "visto", "vistoEn": ahora.isoformat()})
            p = {**p, "estado": "visto"}
        if estado in ESTADOS_ABIERTOS | {"aceptado", "rechazado"}:
            return {"ok": True, "presupuesto": publico(p, hoy)}
        if estado == "sustituido":
            raise ErrorCliente(410, "Este presupuesto se ha cambiado por uno nuevo. Pídenos el enlace nuevo por WhatsApp.")
        raise ErrorCliente(404, "Este presupuesto ya no está disponible.")

    if estado == "aceptado":
        raise ErrorCliente(409, "Este presupuesto ya está aceptado. ¡Gracias!")
    if estado not in ESTADOS_ABIERTOS:
        raise ErrorCliente(409, "Este presupuesto ya no se puede aceptar. Escríbenos por WhatsApp.")
    if caducado(p, hoy):
        raise ErrorCliente(409, "Este presupuesto ha caducado. Escríbenos y te lo actualizamos.")

    if nombre_accion == "rechazar":
        motivo = fw._txt(body.get("motivo"), 500)
        repo.actualizar(pid, {"estado": "rechazado", "rechazo": {"motivo": motivo, "en": ahora.isoformat()}})
        repo.avisar(p, "rechazado")
        return {"ok": True}

    if nombre_accion != "aceptar":
        raise ErrorCliente(404, "Acción desconocida.")
    nombre = re.sub(r"\s+", " ", str(body.get("nombre") or "")).strip()[:120]
    documento = limpiar_documento(str(body.get("documento") or ""))[:12]
    if len(nombre) < 3:
        raise ErrorCliente(400, "Escribe tu nombre y apellidos.")
    if not documento_valido(documento):
        raise ErrorCliente(400, "Revisa el DNI o NIE: la letra no cuadra.")
    if body.get("acepto") is not True:
        raise ErrorCliente(400, "Tienes que aceptar las condiciones para seguir.")
    firma = decodificar_firma(body.get("firma"))
    ruta = repo.guardar_firma(pid, firma)
    aceptacion = {
        "nombre": nombre, "documento": documento, "firmaPath": ruta, "aceptadoEn": ahora.isoformat(),
        "huella": huella_texto(p), "ip": fw.huella_ip(ip, hoy) if ip else "", "agente": (agente or "")[:200],
        "consentimiento": True,
    }
    repo.actualizar(pid, {"estado": "aceptado", "aceptacion": aceptacion})
    repo.al_aceptar(p, documento, ahora)
    repo.avisar(p, "aceptado")
    return {"ok": True, "presupuesto": publico({**p, "estado": "aceptado", "aceptacion": aceptacion}, hoy)}


class FirebaseRepo:
    def __init__(self):
        from firebase_admin import firestore, storage
        self._db = firestore.client()
        self._bucket = storage.bucket()

    def buscar(self, token):
        docs = list(self._db.collection(COLECCION).where("token", "==", token).limit(1).stream())
        return (docs[0].id, docs[0].to_dict()) if docs else None

    def actualizar(self, pid, datos):
        self._db.collection(COLECCION).document(pid).update(datos)

    def guardar_firma(self, pid, png):
        ruta = f"firmas/{pid}.png"
        self._bucket.blob(ruta).upload_from_string(png, content_type="image/png")
        return ruta

    def al_aceptar(self, p, documento, ahora):
        """Pasa el DNI a la ficha del cliente (si no lo tenía) y el trabajo a «aceptado»."""
        if p.get("clienteId"):
            ref = self._db.collection("clientes").document(p["clienteId"])
            c = (ref.get().to_dict() or {})
            if not c.get("documento"):
                ref.update({"documento": documento, "actualizadoEn": ahora.isoformat(), "actualizadoPor": "cliente (firma)"})
        if p.get("trabajoId"):
            ref = self._db.collection("trabajos").document(p["trabajoId"])
            t = ref.get().to_dict() or {}
            if not t.get("date") and t.get("status") != "completado":
                ref.update({"stage": "aceptado", "price": p.get("precio"), "updatedBy": "cliente (firma)",
                            "updatedAt": ahora})

    def avisar(self, p, que):
        try:
            nombre = (p.get("cliente") or {}).get("nombre", "")
            titulo = f"✍️ {nombre} ha aceptado el presupuesto" if que == "aceptado" else f"❌ {nombre} ha rechazado el presupuesto"
            fw.FirebaseFormRepo().avisar(titulo, f"{p.get('numero', '')} · {p.get('total', '')} €")
        except Exception as e:  # noqa: BLE001
            print("aviso presupuesto:", repr(e))


def handle(req, repo_factory=FirebaseRepo, ahora=None):
    origen = req.headers.get("Origin", "")
    cors = {"Access-Control-Allow-Origin": origen, "Vary": "Origin",
            "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Max-Age": "3600"} if origen_permitido(origen) else {"Vary": "Origin"}

    def resp(obj, status=200):
        from firebase_functions import https_fn
        return https_fn.Response(json.dumps(obj, ensure_ascii=False), status=status, mimetype="application/json",
                                 headers={**cors, "Cache-Control": "no-store"})

    if req.method == "OPTIONS":
        return resp({}, 204 if origen_permitido(origen) else 403)
    if req.method != "POST" or not origen_permitido(origen):
        return resp({"ok": False, "error": "No permitido."}, 403)
    if (req.content_length or 0) > 600_000:
        return resp({"ok": False, "error": "Demasiado grande."}, 413)
    nombre_accion = (req.path or "").rstrip("/").rsplit("/", 1)[-1]
    try:
        body = json.loads(req.get_data(as_text=True) or "{}")
        ip = (req.headers.get("X-Forwarded-For", "") or "").split(",")[0].strip()
        r = accion(nombre_accion, body if isinstance(body, dict) else {}, repo_factory(),
                   ahora or datetime.now(timezone.utc), ip, req.headers.get("User-Agent", ""))
        return resp(r)
    except ErrorCliente as e:
        return resp({"ok": False, "error": e.mensaje}, e.status)
    except Exception as e:  # noqa: BLE001
        print("presupuesto_cliente error:", repr(e))
        return resp({"ok": False, "error": "Algo ha fallado. Escríbenos por WhatsApp y lo vemos."}, 500)


try:
    from firebase_functions import https_fn, options

    @https_fn.on_request(region="europe-west1", memory=options.MemoryOption.MB_256, timeout_sec=30, max_instances=4)
    def presupuesto_cliente(req: https_fn.Request) -> https_fn.Response:
        return handle(req)
except ImportError:  # pruebas locales sin firebase_functions
    pass
