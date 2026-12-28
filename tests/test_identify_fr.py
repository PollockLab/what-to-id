"""French translations in identify_fr.js via Node (no browser or network needed):
account project menu, Prioritize sort labels, carried filter notices, and zero-plural grammar."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from what_to_id import page_identify

NODE = shutil.which("node")


def translate(strings: list[str], *, bc: bool = False) -> list[str]:
    fr = page_identify.fill_region(
        (page_identify.ASSETS / "identify_fr.js").read_text(),
        bc=bc,
    )
    i18n = (page_identify.ASSETS / "identify_i18n.js").read_text()
    script = f"""
globalThis.location = {{search: '?lang=fr', href: 'https://example.test/identify.html'}};
globalThis.navigator = {{language: 'fr-CA'}};
globalThis.document = {{
  documentElement: {{lang: 'en'}},
  addEventListener: () => {{}},
  querySelectorAll: () => [],
}};
globalThis.MutationObserver = class {{ observe() {{}} }};
{fr}
{i18n}
const inputs = {json.dumps(strings)};
process.stdout.write(JSON.stringify(inputs.map(s => I18N.tr(s))));
"""
    res = subprocess.run([NODE, "-e", script], check=True, capture_output=True, text=True)
    return json.loads(res.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_account_project_menu_sort_tags_and_carried_filters_translate_in_french():
    cases = {
        "Sign in to count the batch you opened": (
            "Connectez-vous pour compter le lot que vous avez ouvert"
        ),
        "IDs posted in this tab": "Identifications publiées dans cet onglet",
        "0 IDs posted in this tab": "0 identification publiée dans cet onglet",
        "2 IDs posted in this tab": "2 identifications publiées dans cet onglet",
        "Your IDs in ID the Gap": "Vos identifications dans ID the Gap",
        "Add what I identify to the project": "Ajouter ce que j'identifie au projet",
        "1 not added: refused on iNaturalist": "1 non ajoutée : refusée sur iNaturalist",
        "3 not added: refused on iNaturalist": "3 non ajoutées : refusées sur iNaturalist",
        "1 ID from iNaturalist added to the project": (
            "1 identification d'iNaturalist ajoutée au projet"
        ),
        "4 IDs from iNaturalist added to the project": (
            "4 identifications d'iNaturalist ajoutées au projet"
        ),
        "Sign in works on id.openbiodiversity.ca only. This is a preview copy.": (
            "La connexion ne fonctionne que sur id.openbiodiversity.ca."
            " Ceci est une copie d'aperçu."
        ),
        "Not posted: Not signed in": "Non publié : Non connecté",
        "Sort: Blitz the gap · grouped · range ": "Tri : Combler la lacune · regroupées · aire ",
        "Sort: Custom": "Tri : Personnalisé",
        "5 survey days": "5 jours d'inventaire",
        "1 survey days": "1 jour d'inventaire",
        "Survey gap moved to position 1 of 5": "Lacune d'inventaire déplacé à la position 1 sur 5",
        "Kept for the other views, not applied here: Where, Survey gaps, Order, Look-alikes.": (
            "Conservé pour les autres vues, non appliqué ici :"
            " Où, Lacunes d'inventaire, Ordre, Espèces semblables."
        ),
        "Posted Carex aquatilis. ": "Publié : Carex aquatilis. ",
        "None yet": "Aucune encore",
        "Reading Research Grade records in this area…": (
            "Lecture des observations de Qualité recherche dans cette zone…"
        ),
        "Switch to openbiodiversity.ca": "Aller sur openbiodiversity.ca",
        "Habitat model": "Modèle d'habitat",
        "Explore habitat map on openbiodiversity.ca": (
            "Explorer la carte d'habitat sur openbiodiversity.ca"
        ),
        "Model disagreement on openbiodiversity.ca": (
            "Désaccord des modèles sur openbiodiversity.ca"
        ),
        "Open full model on openbiodiversity.ca": (
            "Ouvrir le modèle complet sur openbiodiversity.ca"
        ),
        "Habitat model (ECCC 1 km): 65 % suitable here · 4 of 4 models agree": (
            "Modèle d'habitat (ECCC 1 km) : 65\xa0% favorable ici · 4 modèles sur 4 concordent"
        ),
        (
            "Habitat model (ECCC 1 km): 48 % suitable here · 2 of 4 models agree "
            "(models disagree here: an expert ID helps test the model)"
        ): (
            "Modèle d'habitat (ECCC 1 km) : 48\xa0% favorable ici · 2 modèles sur 4 concordent "
            "(désaccord entre modèles ici : une identification experte aide à tester le modèle)"
        ),
        "Show all species": "Afficher toutes les espèces",
        "No records needing ID in Canada right now for ": (
            "Aucune observation à identifier au Canada pour l'instant pour "
        ),
    }
    keys = list(cases)
    got = dict(zip(keys, translate(keys), strict=True))
    for en, want in cases.items():
        assert got[en] == want, f"{en!r} -> {got[en]!r} != {want!r}"
