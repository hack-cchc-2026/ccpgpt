import sys

if len(sys.argv) > 1 and sys.argv[1] in ("detectar", "instalar", "desinstalar", "verificar"):
    from conector.instalar import main as instalar_main
    raise SystemExit(instalar_main(sys.argv[1:]))

from conector.servidor import main

main()
