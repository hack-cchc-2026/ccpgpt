"""Formas en que una persona puede pedir un proyecto. (prompt, código esperado | None = debe ofrecer candidatos, "nada")"""
C, R, P, H = "20064586", "20079319", "30398027", "20167975"
CASOS = [
    # nombre a secas y variantes de escritura
    ("cesfam pan de azucar", C), ("CESFAM PAN DE AZÚCAR", C), ("Cesfam Rural Pan de Azúcar, Coquimbo", C),
    ("construccion cesfam rural pan de azucar", C), ("pan de azucar cesfam", C), ("cesfam pan azucar", C),
    ("centro de salud familiar pan de azúcar", C), ("consultorio pan de azucar coquimbo cesfam", "20064586"),
    # pedidos conversacionales
    ("dame toda la información del cesfam pan de azúcar", C), ("quiero saber en qué está el cesfam pan de azucar", C),
    ("¿qué pasó con el CESFAM Pan de Azúcar?", C), ("busca el proyecto cesfam pan de azucar porfa", C),
    ("necesito el historial completo del proyecto del cesfam de pan de azucar", C),
    ("cuánto costó el cesfam pan de azucar", C), ("por qué se demoró tanto el cesfam pan de azucar", C),
    ("¿cuántas veces se licitó el cesfam pan de azúcar y por qué quedó desierta?", C),
    ("hola, me puedes ayudar a encontrar el cesfam pan de azucar en el bip? gracias", C),
    ("sácame todas las weas que hay del cesfam pan de azucar", C), ("oye weón busca el cesfam pan de azucar po", C),
    ("analiza el cesfam pan de azucar y dime quién lo financió", C), ("estado actual del cesfam pan de azucar", C),
    ("extrae los documentos del cesfam pan de azucar del banco integrado de proyectos", C),
    ("me interesa revisar la obra del cesfam pan de azucar que está en coquimbo", C),
    ("investiga si el cesfam pan de azucar cambió de código bip", C),
    ("construyeron el cesfam pan de azucar?", C), ("cuándo se construyó el cesfam de pan de azúcar", C),
    ('quiero el "CONSTRUCCION CESFAM RURAL PAN DE AZUCAR" por favor', C),
    # dictado por voz y errores de tipeo
    ("sesfam pan de asucar", C), ("cfam pan de azúcar", C), ("cesfam pan de azucra", C), ("cesfan pan de azucar", C),
    ("sefam pan de asúcar", C), ("busca en el pip el cesfam pan de azucar", C), ("en la página del VIP busca cesfam pan de azucar", C),
    ("cesfampan de azucar", C), ("cesfam pandeazucar", C),
    # por código
    ("20064586", C), ("20064586-0", C), ("20.064.586-0", C), ("bip 20064586", C), ("código BIP: 20064586 - 0", C),
    ("dame todo del proyecto 20064586", C), ("qué es el 20064586-0?", C), ("codigo20064586", C),
    ("el cesfam 20064586 en qué año partió", C),
    # con región, institución o año
    ("cesfam pan de azucar en la región de coquimbo", C), ("cesfam pan de azucar IV región", C),
    ("cesfam pan de azucar cuarta región", C), ("cesfam pan de azucar municipalidad de coquimbo", C),
    ("cesfam pan de azucar 2015", C), ("cesfam pan de azucar entre 2010 y 2016", C),
    ("busca la investigacion evaluacion y ctp camaron nailon 2001", "20156601"),
    ("investigacion evaluacion y ctp camaron nailon 2002", "20167558"),
    # caminos y números
    ("ruta 148 cruce ruta 5 puente queime", R), ("ruta148 puente queime", R), ("ruta 148 pte queime", R),
    ("reposición de la ruta 148 hasta el puente queime", R), ("carretera 148 puente queime", R),
    ("que paso con la ruta 148 entre la ruta 5 y el puente queime", R),
    # otros proyectos
    ("planetario regional del biobio", P), ("planetario biobío", P), ("el planetario de concepción región del bio bio", None),
    ("planetario bio-bio", P), ("planetario octava región", P), ("planetaryo regional viobio", P),
    ("plaza central de pumanque", "40055935"), ("plaza de pumanque", None),
    ("espacio cultural patrimonial chonchi", "40057137"), ("normalizacion hospital dr. sotero del rio", H), ("normalizacion hospital sotero del rio", H),
    # varios posibles: ofrecer candidatos
    ("puente chacao", "30125021"), ("el puente de chacao", "30125021"), ("hospital sotero del río", None), ("cesfam", None),
    ("hospitales en el maule", None), ("proyectos de la comuna de pumanque", None), ("escuelas de coihueco", None),
    ("ciclovía alameda", None), ("muéstrame los puentes de chiloé", None),
    ("compara el 20064586 con el 20079319", None),
    # nada que buscar
    ("hola", "nada"), ("", "nada"), ("gracias", "nada"), ("¿qué puedes hacer?", "nada"), ("???", "nada"),
    ("dame toda la información", "nada"), ("99999999", "nada"), ("xyzzy qwerty plugh", "nada"),
]
