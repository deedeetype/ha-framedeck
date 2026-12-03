#!/usr/bin/env python3
"""Writes custom_components/framedeck/translations/{en,fr}.json.

The same fields (fit, matte, effect...) appear in several actions; writing them once here keeps the two
languages and the actions in step. Run it after changing a text:

    python scripts/translations.py

tests/test_translations.py fails when the files on disk no longer match this script.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "custom_components" / "framedeck" / "translations"

# Every text is a pair: (English, French).
T = tuple[str, str]


def lang(value, i: int):
    """Pick one language out of a tree of pairs."""
    if isinstance(value, tuple):
        return value[i]
    if isinstance(value, dict):
        return {k: lang(v, i) for k, v in value.items()}
    return value


def field(name: T, description: T) -> dict:
    return {"name": name, "description": description}


# ---------------------------------------------------------------------------------------------- shared fields
SOURCE = field(("Picture", "Image"), (
    "A file or a folder (/media/photos/beach.jpg, /media/photos), a web address, a media source, or a camera or image "
    "entity (camera.front_door). From a folder, one picture is chosen.",
    "Un fichier ou un dossier (/media/photos/plage.jpg, /media/photos), une adresse web, une source multimédia, ou une "
    "entité caméra ou image (camera.entree). Dans un dossier, une image est choisie."))
PICK = field(("Choice in a folder", "Choix dans un dossier"), (
    "Which picture of a folder: at random, the newest, the oldest, or one per day (the same all day).",
    "Quelle image du dossier : au hasard, la plus récente, la plus ancienne, ou une par jour (la même toute la journée)."))
FIT = field(("Layout", "Mise en page"), (
    "How the picture is laid on the screen. Automatic chooses from the picture's shape: kept as it is when it matches "
    "the screen, cropped when little is lost, shown whole on a blurred background otherwise.",
    "Comment l'image est placée à l'écran. Automatique choisit selon la forme de l'image : telle quelle si elle "
    "correspond à l'écran, recadrée si la perte est faible, entière sur fond flou sinon."))
FOCUS = field(("Crop around", "Recadrer autour de"), (
    "What a crop keeps. Smart looks for where the detail of the picture is.",
    "Ce qu'un recadrage conserve. Intelligent cherche où se trouve le détail de l'image."))
MATTE = field(("Matte", "Passe-partout"), (
    "The TV's own matte, as type_colour (shadowbox_polar, modern_warm...) or none. The types and colours your TV "
    "offers are listed in the device's diagnostics.",
    "Le passe-partout du téléviseur, sous la forme type_couleur (shadowbox_polar, modern_warm...) ou none. Les types "
    "et couleurs offerts par votre téléviseur figurent dans les diagnostics de l'appareil."))
FRAME = field(("Seasonal frame", "Cadre de saison"), (
    "A decorated frame drawn around the picture (Christmas, snow, Valentine's Day...). It replaces the TV's matte.",
    "Un cadre décoré dessiné autour de l'image (Noël, neige, Saint-Valentin...). Il remplace le passe-partout du "
    "téléviseur."))
EFFECT = field(("Effect", "Effet"), ("A look applied to the picture before it is sent.",
                                    "Un rendu appliqué à l'image avant l'envoi."))
EFFECT_STRENGTH = field(("Effect strength", "Intensité de l'effet"), ("From 0 (none) to 1 (full).",
                                                                      "De 0 (aucun) à 1 (complet)."))
GRAIN = field(("Film grain", "Grain de pellicule"), ("From 0 (none) to 1 (strong).", "De 0 (aucun) à 1 (fort)."))
TITLE = field(("Title", "Titre"), (
    "The name of the picture in Home Assistant, and the first line of the caption.",
    "Le nom de l'image dans Home Assistant, et la première ligne du cartel."))
SUBTITLE = field(("Second line", "Deuxième ligne"), ("The second line of the caption (artist, date, place).",
                                                    "La deuxième ligne du cartel (artiste, date, lieu)."))
CAPTION = field(("Caption", "Cartel"), (
    "Write the title and the second line in a corner of the picture, like a museum label.",
    "Écrire le titre et la deuxième ligne dans un coin de l'image, comme un cartel de musée."))
CAPTION_POSITION = field(("Caption corner", "Coin du cartel"), ("Where the caption is written.", "Où le cartel est écrit."))
BACKGROUND = field(("Bar colour", "Couleur des bandes"), (
    "The colour of the bars when the whole picture is shown with plain bars, as #rrggbb.",
    "La couleur des bandes quand l'image entière est affichée avec des bandes unies, sous la forme #rrggbb."))
SHOW = field(("Show it now", "Afficher maintenant"), (
    "Put the picture on screen once it is sent. Off: it is only added to the TV's pictures.",
    "Afficher l'image une fois envoyée. Désactivé : elle est seulement ajoutée aux images du téléviseur."))
SLOT = field(("Slot", "Emplacement"), (
    "A name of your choice (doorbell, daily...). A picture sent to a slot replaces the previous one sent to the same "
    "slot, which is deleted from the TV.",
    "Un nom de votre choix (sonnette, quotidien...). Une image envoyée dans un emplacement remplace la précédente du "
    "même emplacement, qui est supprimée du téléviseur."))
MIN_QUALITY = field(("Minimum quality", "Qualité minimale"), (
    "Refuse the picture when its resolution is below this level for the screen.",
    "Refuser l'image quand sa résolution est sous ce niveau pour l'écran."))
REUSE = field(("Do not send twice", "Ne pas envoyer deux fois"), (
    "When the same picture, prepared the same way, is already on the TV, show that one instead of sending it again.",
    "Quand la même image, préparée de la même façon, est déjà sur le téléviseur, afficher celle-ci au lieu de la "
    "renvoyer."))
QUERY = field(("Search", "Recherche"), (
    "A word, an artist, a subject (monet, sunflowers, winter). Empty: any work of the gallery.",
    "Un mot, un artiste, un sujet (monet, tournesols, hiver). Vide : n'importe quelle œuvre de la galerie."))
COLLECTION = field(("Collection", "Collection"), (
    "Only this collection of the gallery (impressionists, sea, japan...). Empty: all of them.",
    "Seulement cette collection de la galerie (impressionists, sea, japan...). Vide : toutes."))
CONTENT_ID = field(("Picture", "Image"), (
    "The id the TV gave the picture (MY_F0012). Empty: the picture on screen.",
    "L'identifiant donné par le téléviseur (MY_F0012). Vide : l'image à l'écran."))

PICTURE_FIELDS = {"fit": FIT, "focus": FOCUS, "matte": MATTE, "frame": FRAME, "effect": EFFECT,
                  "effect_strength": EFFECT_STRENGTH, "grain": GRAIN, "title": TITLE, "subtitle": SUBTITLE,
                  "caption": CAPTION, "caption_position": CAPTION_POSITION, "background": BACKGROUND, "show": SHOW,
                  "slot": SLOT, "min_quality": MIN_QUALITY, "reuse": REUSE}

SERVICES = {
    "send_picture": {
        "name": ("Send a picture", "Envoyer une image"),
        "description": (
            "Checks a picture, lays it out for the screen and sends it to the TV. Answers with what was sent and how "
            "good it is.",
            "Vérifie une image, la met en page pour l'écran et l'envoie au téléviseur. Répond avec ce qui a été envoyé "
            "et sa qualité."),
        "fields": {"source": SOURCE, "pick": PICK, **PICTURE_FIELDS},
    },
    "check_picture": {
        "name": ("Check a picture", "Vérifier une image"),
        "description": (
            "Measures a picture against the screen without sending it: quality, sharpness, how much a crop would cut, "
            "and the layout that suits it.",
            "Mesure une image par rapport à l'écran sans l'envoyer : qualité, netteté, part coupée par un recadrage, et "
            "mise en page conseillée."),
        "fields": {"source": SOURCE, "pick": PICK, "matte": MATTE},
    },
    "send_collage": {
        "name": ("Send a collage", "Envoyer un collage"),
        "description": ("Arranges up to six pictures on one screen-sized picture and sends it.",
                        "Dispose jusqu'à six images sur une seule image à la taille de l'écran, puis l'envoie."),
        "fields": {
            "sources": field(("Pictures", "Images"), (
                "Files, web addresses, cameras, or one folder from which the pictures are taken.",
                "Des fichiers, des adresses web, des caméras, ou un dossier dans lequel les images sont prises.")),
            "count": field(("Number of pictures", "Nombre d'images"), (
                "How many pictures to take from a folder. Empty: as many as the layout holds.",
                "Combien d'images prendre dans un dossier. Vide : autant que la disposition en contient.")),
            "pick": PICK,
            "layout": field(("Arrangement", "Disposition"), (
                "Automatic chooses from the number of pictures.", "Automatique choisit selon le nombre d'images.")),
            "background": field(("Background", "Fond"), (
                "night, cream, stone, sage, terracotta, navy, or any colour as #rrggbb.",
                "night, cream, stone, sage, terracotta, navy, ou une couleur sous la forme #rrggbb.")),
            "gutter": field(("Spacing", "Espacement"), ("The space between pictures.", "L'espace entre les images.")),
            "effect": EFFECT, "effect_strength": EFFECT_STRENGTH, "grain": GRAIN,
            "title": field(("Title", "Titre"), ("The name of the collage in Home Assistant.",
                                               "Le nom du collage dans Home Assistant.")),
            "show": SHOW, "slot": SLOT,
        },
    },
    "send_wall": {
        "name": ("Spread a picture over several TVs", "Répartir une image sur plusieurs téléviseurs"),
        "description": (
            "Cuts one picture into panels, one per TV hung side by side, and shows them together.",
            "Découpe une image en panneaux, un par téléviseur accroché côte à côte, et les affiche ensemble."),
        "fields": {
            "screens": field(("TVs, left to right", "Téléviseurs, de gauche à droite"), (
                "The TVs in the order they hang on the wall.",
                "Les téléviseurs dans l'ordre où ils sont accrochés au mur.")),
            "source": SOURCE, "pick": PICK,
            "gap": field(("Gap between screens", "Écart entre les écrans"), (
                "The distance between two screens, as a fraction of one screen's width (0.03 = 3 %). That strip of the "
                "picture is skipped, so lines stay straight from one TV to the next. Empty: the TV's own option.",
                "La distance entre deux écrans, en fraction de la largeur d'un écran (0,03 = 3 %). Cette bande de "
                "l'image est sautée, pour que les lignes restent droites d'un téléviseur à l'autre. Vide : l'option du "
                "téléviseur.")),
            "focus": FOCUS, "effect": EFFECT, "effect_strength": EFFECT_STRENGTH, "grain": GRAIN, "title": TITLE,
            "show": SHOW, "slot": SLOT,
        },
    },
    "send_gallery_artwork": {
        "name": ("Send a gallery artwork", "Envoyer une œuvre de la galerie"),
        "description": (
            "Sends a work of the FrameDeck gallery: public-domain masterpieces already prepared in 4K for the Frame.",
            "Envoie une œuvre de la galerie FrameDeck : des chefs-d'œuvre du domaine public déjà préparés en 4K pour "
            "la Frame."),
        "fields": {
            "query": QUERY,
            "collection": COLLECTION,
            "artwork": field(("Exact artwork", "Œuvre précise"), (
                "The key of one work, as given by a search (gallery:claude-monet-water-lilies). The search is then "
                "ignored.",
                "La clé d'une œuvre, telle que donnée par une recherche (gallery:claude-monet-water-lilies). La "
                "recherche est alors ignorée.")),
            "pick": field(("Choice", "Choix"), (
                "At random, or the picture of the day: the same work all day (the same as in the FrameDeck apps), "
                "another one tomorrow.",
                "Au hasard, ou l'œuvre du jour : la même toute la journée (la même que dans les apps FrameDeck), une "
                "autre demain.")),
            "same_on_all": field(("Same work on every TV", "Même œuvre sur tous les téléviseurs"), (
                "Off: each TV gets its own work.", "Désactivé : chaque téléviseur reçoit sa propre œuvre.")),
            **{k: v for k, v in PICTURE_FIELDS.items() if k not in ("title", "subtitle")},
        },
    },
    "search_gallery": {
        "name": ("Search the gallery", "Chercher dans la galerie"),
        "description": ("Answers with a page of works of the gallery and their keys, without sending anything.",
                        "Répond avec une page d'œuvres de la galerie et leurs clés, sans rien envoyer."),
        "fields": {"query": QUERY, "collection": COLLECTION,
                   "page": field(("Page", "Page"), ("0 is the first page.", "0 est la première page."))},
    },
    "show_artwork": {
        "name": ("Show a stored picture", "Afficher une image enregistrée"),
        "description": ("Puts a picture that is already on the TV on screen, and checks that the TV displays it.",
                        "Affiche une image déjà présente sur le téléviseur, et vérifie que le téléviseur l'affiche."),
        "fields": {"content_id": field(("Picture", "Image"), ("The id the TV gave the picture (MY_F0012).",
                                                             "L'identifiant donné par le téléviseur (MY_F0012)."))},
    },
    "show_random": {
        "name": ("Show a random picture", "Afficher une image au hasard"),
        "description": ("Picks one of the pictures stored on the TV, other than the one on screen.",
                        "Choisit une des images enregistrées sur le téléviseur, autre que celle à l'écran."),
        "fields": {"favorites_only": field(("Favorites only", "Favoris seulement"), (
            "Choose among the favorites.", "Choisir parmi les favoris."))},
    },
    "delete_artworks": {
        "name": ("Delete pictures", "Supprimer des images"),
        "description": (
            "Deletes pictures from the TV. Art Store pictures are never touched.",
            "Supprime des images du téléviseur. Les images de l'Art Store ne sont jamais touchées."),
        "fields": {
            "content_ids": field(("Pictures", "Images"), ("The ids of the pictures to delete.",
                                                         "Les identifiants des images à supprimer.")),
            "sent_by_home_assistant": field(("Everything Home Assistant sent", "Tout ce que Home Assistant a envoyé"), (
                "Delete every picture this integration sent to the TV. Pictures sent from a phone or another app stay.",
                "Supprimer toutes les images que cette intégration a envoyées. Celles envoyées d'un téléphone ou d'une "
                "autre app restent.")),
            "keep_favorites": field(("Keep favorites", "Garder les favoris"), (
                "Never delete a picture marked as a favorite.", "Ne jamais supprimer une image marquée comme favorite.")),
        },
    },
    "set_favorite": {
        "name": ("Mark as favorite", "Marquer comme favori"),
        "description": ("Adds a picture to the TV's favorites, or removes it.",
                        "Ajoute une image aux favoris du téléviseur, ou l'en retire."),
        "fields": {"content_id": CONTENT_ID,
                   "favorite": field(("Favorite", "Favori"), ("Off removes it from the favorites.",
                                                             "Désactivé la retire des favoris."))},
    },
    "set_matte": {
        "name": ("Change the matte", "Changer le passe-partout"),
        "description": (
            "Changes the matte of a stored picture. A TV only allows it for pictures this integration sent.",
            "Change le passe-partout d'une image enregistrée. Un téléviseur ne le permet que pour les images envoyées "
            "par cette intégration."),
        "fields": {"content_id": CONTENT_ID, "matte": MATTE},
    },
    "set_rotation": {
        "name": ("Set the slideshow", "Régler le diaporama"),
        "description": (
            "Sets how often the TV changes picture by itself. The slideshow runs on the TV.",
            "Règle la fréquence à laquelle le téléviseur change d'image tout seul. Le diaporama tourne sur le "
            "téléviseur."),
        "fields": {
            "minutes": field(("Every", "Toutes les"), ("In minutes. 0 switches the slideshow off.",
                                                      "En minutes. 0 arrête le diaporama.")),
            "shuffle": field(("Random order", "Ordre aléatoire"), ("Empty: unchanged.", "Vide : inchangé.")),
        },
    },
    "list_artworks": {
        "name": ("List the pictures", "Lister les images"),
        "description": ("Answers with the pictures stored on the TV and the one on screen.",
                        "Répond avec les images enregistrées sur le téléviseur et celle à l'écran."),
        "fields": {},
    },
}

FITS = {"auto": ("Automatic", "Automatique"), "keep": ("As it is (the TV crops)", "Telle quelle (le téléviseur recadre)"),
        "fill": ("Fill the screen (crop)", "Remplir l'écran (recadrer)"),
        "fit": ("Whole picture, plain bars", "Image entière, bandes unies"),
        "fit_blur": ("Whole picture, blurred background", "Image entière, fond flou"),
        "framed": ("Framed, on a dark blurred background", "Encadrée, sur un fond flou sombre")}
QUALITY = {"none": ("No minimum", "Aucun minimum"), "low": ("Low", "Faible"), "fair": ("Fair", "Passable"),
           "good": ("Good", "Bonne"), "excellent": ("Excellent", "Excellente")}

# The 0.1 names still work (an automation written for them keeps running) and now use the gallery.
_OLD_NOTE = (" (Former name of {new}: the museums were replaced by the FrameDeck gallery.)",
             " (Ancien nom de {new} : les musées ont été remplacés par la galerie FrameDeck.)")
for _old, _new in (("send_museum_artwork", "send_gallery_artwork"), ("search_museums", "search_gallery")):
    _s = SERVICES[_new]
    SERVICES[_old] = {"name": tuple(n + " (0.1)" for n in _s["name"]),
                      "description": tuple(d + _OLD_NOTE[i].format(new="framedeck." + _new) for i, d in enumerate(_s["description"])),
                      "fields": dict(_s["fields"])}

SELECTOR = {
    "fit": {"options": FITS},
    "min_quality": {"options": QUALITY},
    "gallery_pick": {"options": {"random": ("At random", "Au hasard"),
                                 "daily": ("Picture of the day", "L'œuvre du jour")}},
    "orientation": {"options": {"landscape": ("Horizontal", "Horizontal"), "portrait": ("Vertical", "Vertical")}},
    "pick": {"options": {"random": ("At random", "Au hasard"), "newest": ("Newest", "La plus récente"),
                         "oldest": ("Oldest", "La plus ancienne"), "daily": ("One per day", "Une par jour")}},
    "focus": {"options": {"smart": ("Smart", "Intelligent"), "center": ("Centre", "Centre"), "top": ("Top", "Haut"),
                          "bottom": ("Bottom", "Bas"), "left": ("Left", "Gauche"), "right": ("Right", "Droite")}},
    "frame": {"options": {"none": ("None", "Aucun"), "christmas": ("Christmas", "Noël"),
                          "festive": ("Festive red", "Rouge festif"), "snow": ("Snow", "Neige"),
                          "winter": ("Winter night", "Nuit d'hiver"), "valentine": ("Valentine's Day", "Saint-Valentin"),
                          "halloween": ("Halloween", "Halloween"), "gilded": ("Gilded frame", "Cadre doré")}},
    "effect": {"options": {"original": ("None", "Aucun"), "mist": ("Mist", "Brume"), "sunwash": ("Sunwash", "Soleil"),
                           "ember": ("Ember", "Braise"), "noir": ("Noir", "Noir et blanc"), "fade": ("Fade", "Délavé")}},
    "layout": {"options": {"auto": ("Automatic", "Automatique"), "pair": ("Pair", "Duo"),
                           "featured": ("One large, others beside", "Une grande, les autres à côté"),
                           "grid": ("Grid", "Grille"), "triptych": ("Triptych", "Triptyque"), "strip": ("Strip", "Bande"),
                           "free": ("Prints on a table", "Tirages sur une table")}},
    "caption_position": {"options": {"bottom_left": ("Bottom left", "En bas à gauche"),
                                     "bottom_right": ("Bottom right", "En bas à droite"),
                                     "top_left": ("Top left", "En haut à gauche"),
                                     "top_right": ("Top right", "En haut à droite")}},
}

HOST_HELP = ("The TV's IP address, for example 192.168.1.50. On the TV: Settings > General > Network > Network status "
             "> IP settings.",
             "L'adresse IP du téléviseur, par exemple 192.168.1.50. Sur le téléviseur : Paramètres > Général > Réseau > "
             "État du réseau > Paramètres IP.")

CONFIG = {
    "flow_title": ("{name}", "{name}"),
    "step": {
        "user": {
            "title": ("Add a Samsung The Frame TV", "Ajouter un téléviseur Samsung The Frame"),
            "description": (
                "Switch the TV on, then enter its address. The TV will ask you to allow the connection: keep the "
                "remote at hand.",
                "Allumez le téléviseur, puis entrez son adresse. Le téléviseur vous demandera d'autoriser la connexion : "
                "gardez la télécommande à portée de main."),
            "data": {"host": ("Address of the TV", "Adresse du téléviseur")},
            "data_description": {"host": HOST_HELP},
        },
        "confirm": {
            "title": ("{name}", "{name}"),
            "description": (
                "A Samsung The Frame TV was found: {name} ({model}) at {host}.\n\nSwitch it on and keep the remote at "
                "hand: the TV will ask you to allow the connection.",
                "Un téléviseur Samsung The Frame a été trouvé : {name} ({model}) à l'adresse {host}.\n\nAllumez-le et "
                "gardez la télécommande à portée de main : le téléviseur vous demandera d'autoriser la connexion."),
        },
        "pair_failed": {
            "title": ("The TV did not accept the connection", "Le téléviseur n'a pas accepté la connexion"),
            "description": ("Submit to ask {name} again.", "Validez pour redemander à {name}."),
        },
        "reauth_confirm": {
            "title": ("Allow Home Assistant again", "Autoriser de nouveau Home Assistant"),
            "description": (
                "{name} no longer accepts Home Assistant. Switch the TV on and submit: it will ask you to allow the "
                "connection.",
                "{name} n'accepte plus Home Assistant. Allumez le téléviseur et validez : il vous demandera d'autoriser "
                "la connexion."),
        },
        "reconfigure": {
            "title": ("New address for {name}", "Nouvelle adresse pour {name}"),
            "description": ("Enter the address the TV has now.", "Entrez l'adresse actuelle du téléviseur."),
            "data": {"host": ("Address of the TV", "Adresse du téléviseur")},
            "data_description": {"host": HOST_HELP},
        },
    },
    "progress": {
        "waiting_for_tv": (
            "Look at {name}: choose **Allow** with the remote.\n\nNothing on screen? Make sure the TV is on, not only "
            "in Art Mode standby.",
            "Regardez {name} : choisissez **Autoriser** avec la télécommande.\n\nRien à l'écran ? Assurez-vous que le "
            "téléviseur est allumé, pas seulement en veille Art."),
    },
    "error": {
        "cannot_connect": (
            "No Samsung TV answers at this address. Check the address and that the TV is on and on the same network.",
            "Aucun téléviseur Samsung ne répond à cette adresse. Vérifiez l'adresse, et que le téléviseur est allumé "
            "et sur le même réseau."),
        "not_frame": ("This Samsung TV does not report Art Mode: it is not a The Frame.",
                      "Ce téléviseur Samsung n'annonce pas le mode Art : ce n'est pas un The Frame."),
        "invalid_host": ("This is not a valid address.", "Cette adresse n'est pas valide."),
        "another_tv": ("This address belongs to another TV.", "Cette adresse est celle d'un autre téléviseur."),
        "declined": (
            "The connection was refused on the TV. If you chose Deny by mistake: on the TV, Settings > General > "
            "External Device Manager > Device Connection Manager > Device List, remove FrameDeck HA, then try again.",
            "La connexion a été refusée sur le téléviseur. Si vous avez choisi Refuser par erreur : sur le téléviseur, "
            "Paramètres > Général > Gestionnaire de périphériques externes > Gestionnaire de connexion des appareils > "
            "Liste des appareils, retirez FrameDeck HA, puis réessayez."),
        "asleep": ("The TV did not answer in time. Switch it on with the remote, then try again.",
                   "Le téléviseur n'a pas répondu à temps. Allumez-le avec la télécommande, puis réessayez."),
        "pair_failed": ("The TV answered something unexpected. Try again.",
                        "Le téléviseur a répondu quelque chose d'inattendu. Réessayez."),
    },
    "abort": {
        "already_configured": ("This TV is already set up.", "Ce téléviseur est déjà configuré."),
        "already_in_progress": ("This TV is already being set up.", "La configuration de ce téléviseur est déjà en cours."),
        "cannot_connect": ("The TV does not answer.", "Le téléviseur ne répond pas."),
        "not_frame": ("This Samsung TV is not a The Frame.", "Ce téléviseur Samsung n'est pas un The Frame."),
        "reauth_successful": ("Home Assistant is allowed again.", "Home Assistant est de nouveau autorisé."),
        "reconfigure_successful": ("The address was updated.", "L'adresse a été mise à jour."),
    },
}

OPTIONS = {
    "step": {
        "init": {
            "title": ("FrameDeck options", "Options de FrameDeck"),
            "description": (
                "What a picture gets when an automation does not say otherwise.",
                "Ce qui s'applique à une image quand une automatisation ne précise rien."),
            "data": {
                "orientation": ("How the TV hangs", "Sens du téléviseur"),
                "default_fit": ("Layout", "Mise en page"),
                "default_matte": ("Matte", "Passe-partout"),
                "min_quality": ("Minimum quality", "Qualité minimale"),
                "keep_sent": ("Pictures to keep", "Images à garder"),
                "wall_gap": ("Gap to the next screen", "Écart avec l'écran voisin"),
                "scan_interval": ("Check the TV every", "Interroger le téléviseur toutes les"),
            },
            "data_description": {
                "orientation": ("Vertical: pictures are prepared 2160 x 3840.",
                                "Vertical : les images sont préparées en 2160 x 3840."),
                "default_matte": ("type_colour, for example shadowbox_polar, or none.",
                                  "type_couleur, par exemple shadowbox_polar, ou none."),
                "min_quality": ("Pictures below this level are refused.", "Les images sous ce niveau sont refusées."),
                "keep_sent": (
                    "Home Assistant deletes its oldest pictures beyond this number. Never a favorite, never the picture "
                    "on screen, never a picture sent from elsewhere. 0: never delete.",
                    "Home Assistant supprime ses images les plus anciennes au-delà de ce nombre. Jamais un favori, "
                    "jamais l'image à l'écran, jamais une image envoyée d'ailleurs. 0 : ne jamais supprimer."),
                "wall_gap": (
                    "For a picture spread over several TVs: the distance between two screens, as a fraction of one "
                    "screen's width.",
                    "Pour une image répartie sur plusieurs téléviseurs : la distance entre deux écrans, en fraction de "
                    "la largeur d'un écran."),
            },
        },
    },
}

ENTITY = {
    "image": {"artwork": {"name": ("Artwork", "Œuvre")}},
    "switch": {"art_mode": {"name": ("Art Mode", "Mode Art")},
               "shuffle": {"name": ("Slideshow shuffle", "Diaporama aléatoire")}},
    "number": {"brightness": {"name": ("Art Mode brightness", "Luminosité du mode Art")},
               "color_temperature": {"name": ("Art Mode colour tone", "Ton des couleurs du mode Art")}},
    "select": {"rotation": {"name": ("Slideshow", "Diaporama"), "state": {
        "off": ("Off", "Arrêté"), "m3": ("Every 3 minutes", "Toutes les 3 minutes"),
        "m15": ("Every 15 minutes", "Toutes les 15 minutes"), "h1": ("Every hour", "Toutes les heures"),
        "h12": ("Every 12 hours", "Toutes les 12 heures"), "d1": ("Every day", "Tous les jours"),
        "d7": ("Every week", "Toutes les semaines")}}},
    "button": {"next": {"name": ("Next artwork", "Œuvre suivante")},
               "previous": {"name": ("Previous artwork", "Œuvre précédente")},
               "random": {"name": ("Random artwork", "Œuvre au hasard")},
               "refresh": {"name": ("Read the library again", "Relire la bibliothèque")}},
    "sensor": {"current_artwork": {"name": ("Artwork on screen", "Œuvre à l'écran")},
               "artworks": {"name": ("Stored artworks", "Œuvres enregistrées"),
                            "unit_of_measurement": ("pictures", "images")},
               "last_picture_quality": {"name": ("Quality of the last picture sent", "Qualité de la dernière image envoyée"),
                                        "state": {k: v for k, v in QUALITY.items() if k != "none"}}},
}

EXCEPTIONS = {
    "tv_unreachable": ("The TV does not answer on the network ({detail}).",
                       "Le téléviseur ne répond pas sur le réseau ({detail})."),
    "tv_unauthorized": (
        "The TV refuses Home Assistant. Allow it again from the integration's page.",
        "Le téléviseur refuse Home Assistant. Autorisez-le de nouveau depuis la page de l'intégration."),
    "tv_timeout": ("{detail}", "Le téléviseur n'a pas répondu à temps. Vérifiez qu'il est allumé, puis réessayez."),
    "tv_tv_refused": ("{detail}", "Le téléviseur a refusé la demande. {detail}"),
    "tv_protocol": ("{detail}", "Le téléviseur a répondu quelque chose d'inattendu. {detail}"),
    "tv_not_frame": ("{detail}", "Ce téléviseur n'annonce pas le mode Art."),
    "tv_gone": ("This picture is no longer on the TV.", "Cette image n'est plus sur le téléviseur."),
    "tv_unknown": ("{detail}", "{detail}"),
    "not_ready": ("{name} is not ready yet.", "{name} n'est pas encore prêt."),
    "did_not_wake": ("{name} did not wake up. Switch it on with the remote.",
                     "{name} ne s'est pas réveillé. Allumez-le avec la télécommande."),
    "tv_asleep": ("{name} is off. Switch it on, or send with \"Show it now\" so Home Assistant wakes it.",
                  "{name} est éteint. Allumez-le, ou envoyez avec « Afficher maintenant » pour que Home Assistant le "
                  "réveille."),
    "library_empty": ("{name} holds no picture of yours yet.", "{name} ne contient encore aucune image à vous."),
    "unknown_matte": (
        "\"{matte}\" is not a matte this TV offers. Use none, or type_colour with a type among: {types}; and a colour "
        "among: {colors}.",
        "« {matte} » n'est pas un passe-partout offert par ce téléviseur. Utilisez none, ou type_couleur avec un type "
        "parmi : {types} ; et une couleur parmi : {colors}."),
    "unreadable_picture": ("This is not a picture that can be read ({detail}).",
                           "Ce n'est pas une image lisible ({detail})."),
    "bad_option": ("{detail}", "{detail}"),
    "quality_too_low": (
        "The picture is {width} x {height}: its quality for this screen is \"{quality}\", below the minimum "
        "\"{minimum}\". Nothing was sent.",
        "L'image fait {width} x {height} : sa qualité pour cet écran est « {quality} », sous le minimum « {minimum} ». "
        "Rien n'a été envoyé."),
    "source_not_found": ("Nothing was found at {source}.", "Rien n'a été trouvé à {source}."),
    "path_not_allowed": (
        "Home Assistant is not allowed to read {source}. Use the media folder, or add the folder to "
        "allowlist_external_dirs.",
        "Home Assistant n'a pas le droit de lire {source}. Utilisez le dossier média, ou ajoutez le dossier à "
        "allowlist_external_dirs."),
    "folder_empty": ("The folder {source} contains no picture.", "Le dossier {source} ne contient aucune image."),
    "source_too_large": ("{source} is too large.", "{source} est trop volumineux."),
    "download_failed": ("{source} could not be downloaded ({detail}).", "{source} n'a pas pu être téléchargé ({detail})."),
    "bad_source": (
        "\"{source}\" is not something a picture can come from. Use a file, a folder, a web address, a media source, "
        "or a camera or image entity.",
        "« {source} » n'est pas une provenance d'image valide. Utilisez un fichier, un dossier, une adresse web, une "
        "source multimédia, ou une entité caméra ou image."),
    "entity_no_picture": ("{source} gave no picture ({detail}).", "{source} n'a fourni aucune image ({detail})."),
    "not_a_frame": ("{entity} is not a FrameDeck TV.", "{entity} n'est pas un téléviseur FrameDeck."),
    "no_target": ("Choose which TV this is for.", "Choisissez le téléviseur concerné."),
    "wall_same_tv": ("The same TV is listed twice.", "Le même téléviseur figure deux fois."),
    "gallery_nothing": ("No work of the gallery matches \"{query}\".",
                        "Aucune œuvre de la galerie ne correspond à « {query} »."),
    "gallery_failed": ("The gallery could not provide the work: {detail}",
                       "La galerie n'a pas pu fournir l'œuvre : {detail}"),
    "delete_nothing": ("Say which pictures to delete.", "Indiquez quelles images supprimer."),
    "nothing_on_screen": ("{name} shows no picture of yours right now.",
                          "{name} n'affiche aucune image à vous en ce moment."),
    "matte_refused": (
        "The TV refused to change the matte ({detail}). It only allows it for pictures this integration sent, and not "
        "always for the one on screen.",
        "Le téléviseur a refusé de changer le passe-partout ({detail}). Il ne le permet que pour les images envoyées par "
        "cette intégration, et pas toujours pour celle à l'écran."),
}


def build(i: int) -> dict:
    return {
        "config": lang(CONFIG, i),
        "options": lang(OPTIONS, i),
        "entity": lang(ENTITY, i),
        "selector": lang(SELECTOR, i),
        "services": lang(SERVICES, i),
        "exceptions": {k: {"message": v[i]} for k, v in EXCEPTIONS.items()},
    }


def render(i: int) -> str:
    return json.dumps(build(i), ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for i, code in enumerate(("en", "fr")):
        (OUT / f"{code}.json").write_text(render(i), encoding="utf-8")
    print(f"wrote {OUT}/en.json and fr.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
