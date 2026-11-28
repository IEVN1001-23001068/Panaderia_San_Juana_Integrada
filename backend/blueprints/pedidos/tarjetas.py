from flask import abort

TARJETAS_PRUEBA = {
    "demo-4242": "Visa ···· 4242",
    "demo-4444": "Mastercard ···· 4444",
}
NUMEROS_DEMO = {"4242424242424242": "demo-4242", "5555555555554444": "demo-4444"}


def validar_tarjeta(data):
    tarjeta = data.get("tarjeta")
    if not isinstance(tarjeta, dict):
        abort(400, "Captura una de las tarjetas de prueba.")
    numero = tarjeta.get("numero")
    id_ = NUMEROS_DEMO.get(numero.replace(" ", "").replace("-", "")) if isinstance(numero, str) else None
    if (not id_ or tarjeta.get("vencimiento") != "12/30" or tarjeta.get("cvv") != "123"
            or not isinstance(tarjeta.get("titular"), str) or not tarjeta["titular"].strip()
            or len(tarjeta["titular"]) > 100):
        abort(400, "Pago simulado rechazado. Revisa los datos de la tarjeta de prueba.")
    return id_
