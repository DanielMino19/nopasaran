# Monetización · roadmap de opciones (sin decidir todavía)

> **English summary:** exploratory notes on possible business models (selling pre-flashed devices, support, etc.), none implemented. Must never contradict the privacy guarantees.

Este documento es un punto de partida para pensar cómo monetizar NoPasarán,
no una decisión tomada. Ninguna de estas opciones está implementada; son
ideas para evaluar y priorizar en otra conversación, una vez que el
appliance esté probado en hardware real.

Un límite que conviene respetar en cualquier opción que se elija: no
contradecir `PRIVACIDAD.md`. Nada de vender datos de navegación, telemetría
oculta, ni funciones "gratis" que en realidad manden datos a cambio.

## Opciones evaluadas

1. **Vender el dispositivo armado y flasheado (plug & play)**
   El código puede seguir siendo abierto; lo que se cobra es el trabajo de
   elegir el hardware, flashearlo, dejarlo probado y listo para enchufar, más
   la caja/presentación. Es la opción más directa: se vende la comodidad de
   no tener que armarlo vos mismo, no el software.

2. **Listas de bloqueo curadas / actualizaciones administradas**
   Una suscripción que dé acceso a listas de bloqueo mantenidas y probadas
   (por ejemplo, curadas para uso en Argentina, o listas más agresivas
   anti-tracking) y a un canal de actualizaciones ya validado antes de
   publicarse (en vez de seguir el repo público en crudo). El appliance base
   seguiría funcionando sin esto, con las listas por defecto de Pi-hole.

3. **Soporte / instalación asistida**
   Para quien no quiera tocar una terminal: instalación remota guiada,
   ayuda para configurar el router, o soporte cuando algo no anda. Encaja
   bien como complemento de la opción 1 (vender el equipo armado).

4. **Panel multi-sitio** *(requiere desarrollo nuevo, no existe hoy)*
   Si en algún momento hay más de un NoPasarán por cliente (varias casas,
   oficinas), un panel centralizado que muestre el estado de todos a la vez
   podría venderse como plan superior. Es la opción con más trabajo técnico
   por delante.

5. **Marca blanca / reventa**
   Vender el "kit" (hardware + branding NoPasarán) a terceros que lo
   revendan con su propio margen — más una vía de distribución que un
   producto en sí.

## Qué NO evaluar como opción de monetización

- Vender datos de navegación de los dispositivos protegidos: contradice
  directamente lo que el proyecto certifica en `PRIVACIDAD.md`.
- Telemetría "de uso" oculta para justificar precios o analytics: mismo
  problema.
- Degradar el bloqueo de ads en la versión gratuita para empujar a pagar:
  rompe la promesa central del producto ("no pasarán... los ads").
