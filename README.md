# fix-mealie-ingredients

Script Python pour corriger en masse les ingrédients Mealie mal importés — quand tout finit dans le champ `note` au lieu d'être réparti dans `quantité`, `unité` et `aliment`.

## Le problème

Lors de l'import de recettes (scraping web, import JSON…), Mealie place souvent tout le texte de l'ingrédient dans le champ **note**, laissant quantité à `0`, unité et aliment vides :

| Quantité | Unité | Aliment | Note |
|----------|-------|---------|------|
| 0 | | | 150 g Yaourt |
| 0 | | | 1 cuil. à café Cumin |
| 0 | | | 1 gousse Ail |

## La solution

Le script parse intelligemment chaque note et redistribue les données :

| Quantité | Unité | Aliment | Note |
|----------|-------|---------|------|
| 150 | g | Yaourt | |
| 1 | cuillère à café | Cumin | |
| 1 | gousse | Ail | |

## Fonctionnalités

- **Parser français complet** : `g`, `kg`, `cl`, `ml`, `cuil. à café`, `c.c.`, `c.s.`, `c à s`, `gousse`, `tranche`, `pincée`, `sachet`, `boîte`, `botte`, `brin`, `verre`, `poignée`… (~50 variantes gérées)
- **Fractions** : `1/2`, `1,5`, fractions Unicode `½ ¼ ¾`
- **Unités collées** : `500g`, `20cl`, `0,5c.c.`
- **Plages** : `4-5 échalotes` → qty=4, note=`4-5`
- **Parenthèses → notes** : `rhum blanc (marche aussi bien avec vodka)` → aliment=`rhum blanc`, note=`marche aussi bien avec vodka`
- **Détection food "sale"** : les textes contenant `+`, `, qui` ou des quantités secondaires sont redirigés vers `note` pour ne pas polluer la liste d'aliments Mealie
- **Tirets/puces** : `- 4 glaçons` → qty=4, aliment=`glaçons`
- **Apostrophes courbes** : normalisation `'` → `'`
- **Normalisation des unités** : `cuil. à café`, `c.c.`, `càc`, `C.A.C` → `cuillère à café`
- **Création auto** des foods/units manquants via l'API Mealie
- **Dry-run par défaut** : simulation complète avant toute modification
- **Mode recette unique** : test sur un seul slug avant apply global

## Prérequis

```
pip install requests
```

## Configuration

Éditer les variables en haut du script :

```python
MEALIE_URL = "https://mealie.example.com"
API_TOKEN = "votre-token-api"
```

Le token se génère dans Mealie : **Settings > API Tokens**.

## Usage

```bash
# Dry-run : voir ce qui serait corrigé (ne modifie rien)
python fix_mealie_ingredients.py

# Tester sur une seule recette
python fix_mealie_ingredients.py --recipe poulet-tikka-massala

# Appliquer les corrections
python fix_mealie_ingredients.py --apply

# Debug : afficher le payload JSON envoyé
python fix_mealie_ingredients.py --apply --debug --recipe mon-slug
```

## Exemple de sortie

```
📥 Récupération de toutes les recettes...
   92 recettes trouvées
📥 Chargement des aliments et unités existants...
   2678 aliments trouvés
   23 unités trouvées

[APPLIED] 📖 Poulet tikka massala (poulet-tikka-massala)
   Ingrédients: 18 total, 18 à corriger, 0 OK
   4 Blancs de poulet                → qty=4.0   unit=—                food=Blancs de poulet
   150 g Yaourt                      → qty=150.0 unit=g                food=Yaourt
   1 gousse Ail                      → qty=1.0   unit=gousse           food=Ail
   1 cuil. à café Cumin              → qty=1.0   unit=cuillère à café  food=Cumin

📊 Résumé: 548 ingrédients corrigés dans 92 recettes
```

## Limites

Certains cas trop ambigus restent à corriger manuellement :

- Doubles ingrédients : `0,5kg d'abricot + 0,5kg de pêche`
- Instructions dans le texte : `Moutarde pour badigeonner le lapin + 1 c.s. de moutarde`
- Texte libre complexe : `700g de pommes, qui feront 400g pelées`

Le script place ces cas dans le champ `note` plutôt que de polluer la liste d'aliments.

## Licence

MIT
