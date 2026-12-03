"""
Responde comentarios puntuales (los que Claude redacta y David autorizó).
Entrada: variable RESPUESTAS con JSON [{"red": "ig"|"fb", "id": "<id del comentario>", "texto": "..."}].
Uso: RESPUESTAS='[...]' python scripts/responder_manual.py
"""
import json, os, sys
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from facebook import GRAPH, _ids  # noqa: E402


def main():
    _, token = _ids()
    items = json.loads(os.environ.get("RESPUESTAS", "[]"))
    fallos = 0
    for it in items:
        red, cid, texto = it["red"], str(it["id"]), it["texto"].strip()
        url = f"{GRAPH}/{cid}/replies" if red == "ig" else f"{GRAPH}/{cid}/comments"
        r = requests.post(url, data={"message": texto, "access_token": token}, timeout=60)
        try:
            data = r.json()
        except ValueError:
            data = {"raw": r.text[:200]}
        if r.ok and data.get("id"):
            print(f"✅ {red} {cid} → respuesta {data['id']}")
        else:
            fallos += 1
            print(f"❌ {red} {cid}: {str(data.get('error', data))[:300]}")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
