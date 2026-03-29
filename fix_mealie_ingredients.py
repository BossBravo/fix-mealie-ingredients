#!/usr/bin/env python3
"""
fix_mealie_ingredients.py
Corrige les ingrédients Mealie importés dans le champ "note"
en parsant quantité, unité et aliment correctement.

Usage:
  python3 fix_mealie_ingredients.py                  # Dry-run (affiche sans modifier)
  python3 fix_mealie_ingredients.py --apply           # Applique les modifications
  python3 fix_mealie_ingredients.py --recipe "slug"   # Traite une seule recette
"""

import argparse
import json
import re
import sys
from urllib.parse import urljoin

try:
    import requests
except ImportError:
    print("pip install requests --break-system-packages")
    sys.exit(1)

# ─── Configuration ────────────────────────────────────────────────────────────
MEALIE_URL = "https://mealie.example.com"
API_TOKEN = "votre-token-api"
# ──────────────────────────────────────────────────────────────────────────────

HEADERS = {
    "Authorization": f"Bearer {API_TOKEN}",
    "Content-Type": "application/json",
    "Accept": "application/json",
}

# Unités françaises reconnues (ordre important : les plus longues d'abord)
KNOWN_UNITS = [
    # Cuillères à soupe - toutes variantes
    "cuillères à soupe", "cuillère à soupe", "cuillères soupe", "cuillère soupe",
    "cuil. à soupe", "c. à soupe", "c. à s.", "c à s",
    "cas", "càs", "C.A.S", "c.s.",
    # Cuillères à café - toutes variantes
    "cuillères à café", "cuillère à café", "cuillères café", "cuillère café",
    "cuil. à café", "c. à café", "c. à c.", "c à c",
    "cac", "càc", "C.A.C", "c.c.",
    # Poids
    "kg", "g", "mg",
    # Volumes
    "litre", "litres", "l", "dl", "cl", "ml",
    # Comptage avec variantes parenthèses
    "gousse", "gousses",
    "tranche", "tranches",
    "feuille", "feuilles",
    "botte", "bottes",
    "brin", "brins",
    "pincée(s)", "pincée", "pincées",
    "poignée(s)", "poignée", "poignées",
    "verre", "verres",
    "tasse", "tasses",
    "bol", "bols",
    "sachet", "sachets",
    "boîte", "boîtes", "boite", "boites",
    "pot", "pots",
    "barquette", "barquettes",
    "filet", "filets",
    "morceau", "morceaux",
    "noix", "noisette",
    "trait", "traits",
    "paquet", "paquets",
    "tablette", "tablettes",
    "cs", "cc",
    "tbsp", "tsp", "cup", "cups", "oz", "lb",
]

# Normalisation des unités vers forme canonique Mealie
UNIT_NORMALIZE = {
    "cuillères à soupe": "cuillère à soupe",
    "cuillères soupe": "cuillère à soupe",
    "cuillère soupe": "cuillère à soupe",
    "cuil. à soupe": "cuillère à soupe",
    "c. à soupe": "cuillère à soupe",
    "c. à s.": "cuillère à soupe",
    "c à s": "cuillère à soupe",
    "cas": "cuillère à soupe",
    "càs": "cuillère à soupe",
    "C.A.S": "cuillère à soupe",
    "c.s.": "cuillère à soupe",
    "cs": "cuillère à soupe",
    "tbsp": "cuillère à soupe",
    "cuillères à café": "cuillère à café",
    "cuillères café": "cuillère à café",
    "cuillère café": "cuillère à café",
    "cuil. à café": "cuillère à café",
    "c. à café": "cuillère à café",
    "c. à c.": "cuillère à café",
    "c à c": "cuillère à café",
    "cac": "cuillère à café",
    "càc": "cuillère à café",
    "C.A.C": "cuillère à café",
    "c.c.": "cuillère à café",
    "cc": "cuillère à café",
    "tsp": "cuillère à café",
    "gousses": "gousse",
    "tranches": "tranche",
    "feuilles": "feuille",
    "bottes": "botte",
    "brins": "brin",
    "pincée(s)": "pincée",
    "pincées": "pincée",
    "poignée(s)": "poignée",
    "poignées": "poignée",
    "verres": "verre",
    "tasses": "tasse",
    "bols": "bol",
    "sachets": "sachet",
    "boîtes": "boîte",
    "boite": "boîte",
    "boites": "boîte",
    "pots": "pot",
    "barquettes": "barquette",
    "filets": "filet",
    "morceaux": "morceau",
    "paquets": "paquet",
    "tablettes": "tablette",
    "litres": "litre",
    "traits": "trait",
    "cups": "cup",
}


def parse_fraction(s: str) -> float | None:
    """Parse '1/2', '3/4', '1', '1.5', '0,5' etc."""
    s = s.strip().replace(",", ".")
    # Fraction mixte : "1 1/2"
    m = re.match(r"^(\d+)\s+(\d+)/(\d+)$", s)
    if m:
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    # Fraction simple : "1/2"
    m = re.match(r"^(\d+)/(\d+)$", s)
    if m:
        return int(m.group(1)) / int(m.group(2))
    # Nombre décimal
    try:
        return float(s)
    except ValueError:
        return None


def parse_ingredient(note: str) -> dict:
    """
    Parse une chaîne d'ingrédient française.
    Retourne {"quantity": float|None, "unit": str|None, "food": str, "note": str}
    """
    original = note
    text = note.strip()
    if not text:
        return {"quantity": None, "unit": None, "food": "", "note": original}

    # Normaliser les apostrophes courbes → droites
    text = text.replace("\u2019", "'").replace("\u2018", "'")

    # Retirer les tirets/puces en début de ligne ("- 4 glacons" → "4 glacons")
    text = re.sub(r"^[-–—•]\s*", "", text).strip()

    # Convertir les fractions Unicode en début de chaîne
    unicode_fractions = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3"}
    for uf, frac in unicode_fractions.items():
        if text.startswith(uf):
            text = frac + text[len(uf):]
            break

    quantity = None
    unit = None
    food = text
    range_note = ""

    # 1) Extraire la quantité en début de chaîne
    # D'abord tester les plages "4-5", "2-3" → prendre la première valeur, garder la plage en note
    range_match = re.match(r"^(\d+)\s*[-–]\s*(\d+)\s+", text)
    if range_match:
        quantity = float(range_match.group(1))
        range_note = f"{range_match.group(1)}-{range_match.group(2)}"
        text = text[range_match.end():].strip()
    else:
        qty_pattern = r"^(\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?|\d+\s+\d+/\d+)"
        m = re.match(qty_pattern, text)
        if m:
            quantity = parse_fraction(m.group(1))
            text = text[m.end():].strip()
        else:
            # Pas de quantité → extraire les parenthèses éventuelles puis retourner
            paren_match = re.search(r"\s*\(([^)]+)\)\s*$", text)
            if paren_match:
                return {"quantity": None, "unit": None,
                        "food": text[:paren_match.start()].strip(),
                        "note": paren_match.group(1).strip()}
            return {"quantity": None, "unit": None, "food": text, "note": ""}

    # 2) Chercher une unité connue en début du reste
    text_lower = text.lower()
    matched_unit = None
    for u in KNOWN_UNITS:
        u_lower = u.lower()
        if text_lower.startswith(u_lower):
            # Vérifier que c'est bien un mot complet (suivi d'espace, fin, ou "de/d'")
            after = text[len(u):]
            if after == "" or after[0] in (" ", "\t"):
                matched_unit = u
                text = after.strip()
                break
            # Cas "2g" collé — seulement si le reste ne commence pas par une lettre
            if u_lower in ("g", "kg", "mg", "ml", "cl", "dl", "l"):
                if not after or not after[0].isalpha():
                    matched_unit = u
                    text = after.strip()
                    break

    if matched_unit:
        unit = UNIT_NORMALIZE.get(matched_unit, matched_unit)

    # 3) Nettoyer le début du nom (retirer "de ", "d'", "du ", "des ")
    text = re.sub(r"^(de\s+|d[\u2019']|du\s+|des\s+)", "", text, flags=re.IGNORECASE).strip()

    food = text if text else ""
    ingredient_note = ""

    # 4) Extraire le contenu entre parenthèses → champ note
    paren_match = re.search(r"\s*\(([^)]+)\)\s*$", food)
    if paren_match:
        ingredient_note = paren_match.group(1).strip()
        food = food[:paren_match.start()].strip()

    # 5) Détecter les noms d'aliments "pollués" → déplacer le surplus en note
    #    pour ne pas salir la liste d'aliments Mealie
    dirty_patterns = [
        r' \+ ',                                    # "beurre + une noix pour le moule"
        r', qui ',                                  # "pommes, qui feront 400g..."
        r'\d+[.,]?\d*\s*(g|kg|mg|cl|ml|dl|l)\b',  # quantité secondaire dans le food
    ]
    is_dirty = any(re.search(p, food, re.IGNORECASE) for p in dirty_patterns)
    if is_dirty and food:
        # Tenter de couper au premier séparateur suspect
        split_match = re.search(r'\s*(\+|, qui\b|, pour\b)', food)
        if split_match:
            surplus = food[split_match.end():].strip()
            if ingredient_note:
                ingredient_note = surplus + ", " + ingredient_note
            else:
                ingredient_note = surplus
            food = food[:split_match.start()].strip()
        else:
            # Pas de point de coupe clair → tout en note, food vide
            if ingredient_note:
                ingredient_note = food + " (" + ingredient_note + ")"
            else:
                ingredient_note = food
            food = ""

    # Combiner les notes (plage de quantité + parenthèses)
    notes = [n for n in [range_note, ingredient_note] if n]
    final_note = ", ".join(notes)

    # Si on a une quantité mais ni unité ni food, c'est probablement mal parsé
    if quantity is not None and not food and not unit:
        return {"quantity": None, "unit": None, "food": original.strip(), "note": ""}

    return {
        "quantity": quantity,
        "unit": unit,
        "food": food,
        "note": final_note,
    }


def api_get(path: str, params: dict = None):
    url = urljoin(MEALIE_URL + "/", path.lstrip("/"))
    r = requests.get(url, headers=HEADERS, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def api_post(path: str, data: dict):
    url = urljoin(MEALIE_URL + "/", path.lstrip("/"))
    r = requests.post(url, headers=HEADERS, json=data, timeout=30)
    if not r.ok:
        print(f"      POST {r.status_code}: {r.text[:300]}")
    r.raise_for_status()
    return r.json()


def api_put(path: str, data: dict):
    url = urljoin(MEALIE_URL + "/", path.lstrip("/"))
    r = requests.put(url, headers=HEADERS, json=data, timeout=30)
    if not r.ok:
        print(f"      PUT {r.status_code}: {r.text[:500]}")
    r.raise_for_status()
    return r.json()


def api_patch(path: str, data: dict):
    url = urljoin(MEALIE_URL + "/", path.lstrip("/"))
    r = requests.patch(url, headers=HEADERS, json=data, timeout=30)
    if not r.ok:
        print(f"      PATCH {r.status_code}: {r.text[:500]}")
    r.raise_for_status()
    return r.json()


# ─── Cache des foods et units Mealie ──────────────────────────────────────────
_foods_cache = {}   # name_lower → {"id": ..., "name": ...}
_units_cache = {}   # name_lower → {"id": ..., "name": ...}


def _fetch_all_paginated(path: str) -> list:
    """Récupère tous les items d'un endpoint paginé."""
    page = 1
    all_items = []
    while True:
        data = api_get(path, params={"page": page, "perPage": 100})
        items = data.get("items", [])
        all_items.extend(items)
        total_pages = data.get("totalPages", data.get("total_pages", 1))
        if page >= total_pages or not items:
            break
        page += 1
    return all_items


def load_foods_and_units():
    """Charge le cache des foods et units existants."""
    global _foods_cache, _units_cache
    print("📥 Chargement des aliments et unités existants...")
    foods = _fetch_all_paginated("/api/foods")
    for f in foods:
        _foods_cache[f["name"].lower().strip()] = {"id": f["id"], "name": f["name"]}
    print(f"   {len(_foods_cache)} aliments trouvés")

    units = _fetch_all_paginated("/api/units")
    for u in units:
        _units_cache[u["name"].lower().strip()] = {"id": u["id"], "name": u["name"]}
        # Aussi indexer par abbreviation si présente
        if u.get("abbreviation"):
            _units_cache[u["abbreviation"].lower().strip()] = {"id": u["id"], "name": u["name"]}
    print(f"   {len(units)} unités trouvées")


def get_or_create_food(name: str) -> dict:
    """Retourne {id, name} d'un food existant ou en crée un nouveau."""
    key = name.lower().strip()
    if key in _foods_cache:
        return _foods_cache[key]
    # Créer
    result = api_post("/api/foods", {"name": name})
    entry = {"id": result["id"], "name": result.get("name", name)}
    _foods_cache[key] = entry
    return entry


def get_or_create_unit(name: str) -> dict:
    """Retourne {id, name} d'une unit existante ou en crée une nouvelle."""
    key = name.lower().strip()
    if key in _units_cache:
        return _units_cache[key]
    # Créer
    result = api_post("/api/units", {"name": name})
    entry = {"id": result["id"], "name": result.get("name", name)}
    _units_cache[key] = entry
    return entry


def get_all_recipes() -> list:
    """Récupère tous les slugs de recettes."""
    page = 1
    per_page = 100
    all_recipes = []
    while True:
        data = api_get("/api/recipes", params={"page": page, "perPage": per_page})
        items = data.get("items", [])
        all_recipes.extend(items)
        total_pages = data.get("totalPages", data.get("total_pages", 1))
        if page >= total_pages or not items:
            break
        page += 1
    return all_recipes


def needs_fix(ingredient: dict) -> bool:
    """Vérifie si un ingrédient a besoin d'être corrigé."""
    note = (ingredient.get("note") or "").strip()
    qty = ingredient.get("quantity") or 0
    food = ingredient.get("food")
    food_name = ""
    if isinstance(food, dict):
        food_name = (food.get("name") or "").strip()
    elif isinstance(food, str):
        food_name = food.strip()

    # Besoin de fix si : note non vide ET (quantité == 0 ET pas de food)
    # OU si le champ "originalText" est rempli mais pas food
    if note and qty == 0 and not food_name:
        return True
    if note and not food_name:
        return True
    return False


def fix_recipe(slug: str, dry_run: bool = True, args_debug: bool = False) -> dict:
    """Corrige les ingrédients d'une recette. Retourne les stats."""
    recipe = api_get(f"/api/recipes/{slug}")
    recipe_name = recipe.get("name", slug)
    ingredients = recipe.get("recipeIngredient", [])

    stats = {"name": recipe_name, "slug": slug, "total": len(ingredients), "fixed": 0, "skipped": 0, "details": []}

    modified = False
    for i, ing in enumerate(ingredients):
        if not needs_fix(ing):
            stats["skipped"] += 1
            continue

        note = (ing.get("note") or "").strip()
        if not note:
            # Vérifier aussi originalText
            note = (ing.get("originalText") or "").strip()
        if not note:
            stats["skipped"] += 1
            continue

        parsed = parse_ingredient(note)
        detail = {"original": note, "parsed": parsed}
        stats["details"].append(detail)

        if dry_run:
            stats["fixed"] += 1
            continue

        # Appliquer les modifications
        if parsed["quantity"] is not None:
            ing["quantity"] = parsed["quantity"]
        if parsed["unit"]:
            ing["unit"] = get_or_create_unit(parsed["unit"])
        else:
            ing["unit"] = None
        if parsed["food"]:
            ing["food"] = get_or_create_food(parsed["food"])
        else:
            ing["food"] = None
        ing["note"] = parsed["note"]

        stats["fixed"] += 1
        modified = True

    if modified and not dry_run:
        # Debug: afficher le premier ingrédient modifié
        if args_debug:
            import json as _json
            for ing in ingredients:
                if ing.get("food") and isinstance(ing["food"], dict) and "name" in ing["food"]:
                    print(f"      [DEBUG] Exemple payload ingrédient:")
                    print(f"      {_json.dumps(ing, ensure_ascii=False, indent=2)[:600]}")
                    break

        # Méthode 1: PATCH avec juste les ingrédients
        recipe["recipeIngredient"] = ingredients
        try:
            api_patch(f"/api/recipes/{slug}", {"recipeIngredient": ingredients})
        except requests.exceptions.HTTPError:
            # Méthode 2: PUT avec la recette complète
            try:
                api_put(f"/api/recipes/{slug}", recipe)
            except requests.exceptions.HTTPError as e:
                print(f"      ⚠️  PUT aussi échoué: {e}")
                raise

    return stats


def print_stats(stats: dict, dry_run: bool):
    prefix = "[DRY-RUN] " if dry_run else "[APPLIED] "
    if stats["fixed"] == 0:
        return  # Rien à afficher

    print(f"\n{prefix}📖 {stats['name']} ({stats['slug']})")
    print(f"   Ingrédients: {stats['total']} total, {stats['fixed']} à corriger, {stats['skipped']} OK")

    for d in stats["details"]:
        p = d["parsed"]
        qty_str = f"{p['quantity']}" if p["quantity"] is not None else "—"
        unit_str = p["unit"] or "—"
        food_str = p["food"] or "—"
        print(f"   {d['original']:<40} → qty={qty_str:<6} unit={unit_str:<20} food={food_str}")
        if p.get("note"):
            print(f"   {'':40}    note: {p['note']}")


def main():
    parser = argparse.ArgumentParser(description="Fix Mealie ingredient parsing")
    parser.add_argument("--apply", action="store_true", help="Appliquer les modifications (sinon dry-run)")
    parser.add_argument("--recipe", type=str, help="Traiter un seul slug de recette")
    parser.add_argument("--debug", action="store_true", help="Afficher aussi les ingrédients déjà OK")
    args = parser.parse_args()

    dry_run = not args.apply

    if API_TOKEN == "REMPLACER_PAR_TON_TOKEN":
        print("❌ Configure API_TOKEN dans le script d'abord !")
        sys.exit(1)

    print(f"🔗 Mealie: {MEALIE_URL}")
    print(f"📋 Mode: {'DRY-RUN (simulation)' if dry_run else '⚠️  APPLICATION RÉELLE'}")
    print("=" * 80)

    if args.recipe:
        slugs = [args.recipe]
    else:
        print("📥 Récupération de toutes les recettes...")
        recipes = get_all_recipes()
        slugs = [r["slug"] for r in recipes]
        print(f"   {len(slugs)} recettes trouvées")

    # Charger le cache foods/units uniquement en mode apply
    if not dry_run:
        load_foods_and_units()

    total_fixed = 0
    total_recipes_fixed = 0

    for slug in slugs:
        try:
            stats = fix_recipe(slug, dry_run=dry_run, args_debug=args.debug)
            print_stats(stats, dry_run)
            if stats["fixed"] > 0:
                total_fixed += stats["fixed"]
                total_recipes_fixed += 1
        except Exception as e:
            print(f"\n❌ Erreur sur {slug}: {e}")

    print("\n" + "=" * 80)
    print(f"📊 Résumé: {total_fixed} ingrédients à corriger dans {total_recipes_fixed} recettes")
    if dry_run and total_fixed > 0:
        print("💡 Relance avec --apply pour appliquer les corrections")


if __name__ == "__main__":
    main()
