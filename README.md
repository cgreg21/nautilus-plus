# nautilus-plus

Des extensions pour Fichiers (Nautilus), l'explorateur de fichiers de GNOME. Chaque fonction est dans son propre fichier : on peut n'installer que celles que l'on veut.

Testé avec Nautilus 51.2 sur Fedora 45.

## Fonctions

| Fichier | Ce qu'il ajoute |
|---|---|
| `backspace-up.py` | Retour arrière ouvre le dossier parent |
| `status-bar.py` | Barre d'état : nombre d'éléments, sélection et sa taille, dépôt Git, espace libre |
| `previews.py` | Menu d'affichage (flèche à côté du bouton de vue) → Afficher les aperçus locaux |
| `preview-panel.py` | Menu d'affichage → Panneau d'aperçu, à droite : image, PDF, vidéo ou texte du fichier sélectionné, et ses informations |
| `compact-sidebar.py` | Menu principal (☰) → Réduire la barre latérale à ses icônes |
| `go-to-folder.py` | Menu principal (☰) → Aller à un dossier, ou Ctrl+G : quelques lettres, et les dossiers les plus utilisés |
| `last-session.py` | Onglets et fenêtres de la dernière fois rouverts avec Nautilus, réglable dans le menu principal (☰) → Rouvrir la dernière session |
| `bookmark-icons.py` | Une icône par signet dans la barre latérale : l'initiale de son nom, ou une icône au choix (clic droit → Icône du signet) |
| `copy-path.py` | Clic droit → Copier le chemin (complet, nom seul, pour le terminal) |
| `move-to.py` | Clic droit → Déplacer vers un dossier récent |
| `open-in-code.py` | Clic droit → Ouvrir dans VS Code |
| `new-file.py` | Clic droit sur le fond → Nouveau fichier vide, puis son nom |
| `paste-text.py` | Ctrl+V d'un texte copié, ou clic droit sur le fond → Coller le texte en fichier |
| `image-actions.py` | Clic droit → Modifier l'image : convertir, réduire, pivoter, retirer les métadonnées |
| `checksum.py` | Clic droit → Somme de contrôle, comparée à celle du presse-papiers |
| `color-tags.py` | Clic droit → Étiquettes de couleur, et leur colonne |
| `find-by-color.py` | Clic droit sur le fond → Rechercher par couleur (demande `color-tags.py`) |
| `more-columns.py` | Colonnes Dimensions, Durée et Git |
| `folder-size.py` | Colonne Taille réelle, pour les dossiers |
| `smb-anonymous.py` | Partages SMB ouverts en anonyme : la question n'est plus posée les fois suivantes |
| `smb-reconnect.py` | Partages SMB rouverts à l'ouverture de Nautilus, réglable dans le menu principal (☰) → Reconnecter les partages SMB |
| `shortcuts.py` | Raccourcis clavier pour ces fonctions, réglables dans le menu principal (☰) |

## Installation

1. Installer ce dont les extensions ont besoin :

   ```sh
   sudo dnf install nautilus-python ImageMagick ImageMagick-heic python3-pillow git
   ```

   `ImageMagick-heic` ne sert qu'aux photos HEIC. La colonne Durée utilise `ffprobe`, fourni avec FFmpeg. Les photos d'iPhone demandent aussi un décodeur HEVC, que Fedora ne fournit pas : c'est le paquet `libheif-freeworld` de RPM Fusion.

2. Télécharger le projet, dans un dossier à garder, puis lier les extensions :

   ```sh
   git clone https://github.com/cgreg21/nautilus-plus.git
   cd nautilus-plus
   mkdir -p ~/.local/share/nautilus-python/extensions
   ln -s "$PWD"/*.py ~/.local/share/nautilus-python/extensions/
   ```

   Il faut des liens et non des copies : les extensions retrouvent ainsi les dossiers `tools` et `icons`. Pour n'en installer qu'une, ne lier que son fichier.

3. Relancer Nautilus. Cette commande ferme toutes ses fenêtres :

   ```sh
   nautilus -q
   ```

Les colonnes sont masquées au départ : en vue liste (Ctrl+1), les cocher dans « Colonnes visibles ».

## Aller à un dossier

`go-to-folder.py` propose les dossiers déjà ouverts, les signets, les dossiers habituels et leurs sous-dossiers. Les plus utilisés viennent en premier, et une visite compte moitié moins après un mois. Entrée ouvre le dossier, Ctrl+Entrée l'ouvre dans un nouvel onglet. La croix d'une ligne oublie ses visites. Le raccourci Ctrl+G demande `shortcuts.py`. La liste reste sur l'ordinateur.

## Déplacer vers un dossier récent

`move-to.py` propose jusqu'à huit dossiers : les dernières destinations, puis les dossiers les plus utilisés et les signets. Avec `go-to-folder.py`, « Autre dossier… » (Ctrl+Alt+M avec `shortcuts.py`) en trouve un autre en quelques lettres. C'est Nautilus qui déplace : il demande quoi faire si un fichier du même nom existe, et Ctrl+Z annule.

## Coller un texte en fichier

`paste-text.py` demande un nom avant de créer le fichier, avec une terminaison proposée selon le texte (`.txt`, `.html`, `.json`, `.sh`…). Un fichier qui existe n'est jamais remplacé : le nouveau prend un numéro. Les images copiées n'en ont pas besoin, Nautilus les colle déjà en fichiers.

## Dernière session

`last-session.py` rouvre les onglets quand Nautilus s'ouvre de lui-même sur le dossier personnel. Quand une autre application lui demande un dossier précis, il montre ce dossier, et la session reste pour la fois suivante. Les dossiers disparus sont ignorés, et l'onglet d'un partage réseau revient quand le partage est connecté. Les adresses des onglets sont enregistrées sur l'ordinateur ; désactiver la fonction les efface.

## Partages SMB

`smb-reconnect.py` rouvre les partages qui étaient connectés la dernière fois, sans jamais poser de question. Il faut donc que le mot de passe soit enregistré (« Se souvenir pour toujours ») ou, pour un partage anonyme, que `smb-anonymous.py` soit installé. Les autres se rouvrent à la main, comme d'habitude. Éjecter un partage dans Nautilus le retire de la liste. Aucun mot de passe n'est enregistré par ces extensions.

## Mise à jour et désinstallation

Après une modification des fichiers, `nautilus -q` suffit.

Pour retirer une extension, supprimer son lien, puis relancer Nautilus :

```sh
rm ~/.local/share/nautilus-python/extensions/status-bar.py
```

Les raccourcis choisis sont dans `~/.config/nautilus-plus/shortcuts.json`, l'état de la barre latérale dans `sidebar.json`, celui du panneau d'aperçu dans `preview-panel.json`, la dernière session dans `last-session.json`, les dossiers visités dans `folder-visits.json`, les dernières destinations dans `move-to.json`, les icônes de signets dans `bookmark-icons.json`, les partages anonymes dans `smb-anonymous.json` et ceux à reconnecter dans `smb-reconnect.json`, au même endroit. Les étiquettes sont dans les fichiers eux-mêmes (attribut `user.xdg.tags`).

## Si quelque chose ne marche pas

Certaines fonctions s'appuient sur l'interface interne de Nautilus, qui peut changer d'une version à l'autre : la barre d'état, les aperçus et leur panneau, la barre latérale réduite, les icônes de signets, la dernière session, « Aller à un dossier », Ctrl+V d'un texte, les partages anonymes et l'entrée de menu de leur reconnexion, les raccourcis, Retour arrière, le nouveau fichier vide et la colonne Taille réelle. Pour voir les erreurs :

```sh
nautilus -q
nautilus
```

Elles s'affichent dans le terminal.

## Licence

Nautilus Plus est un logiciel libre, distribué selon les termes de la licence publique générale GNU (GPL), version 3 ou, à votre choix, toute version ultérieure. Il est fourni sans aucune garantie. Le texte complet est dans le fichier [LICENSE](LICENSE).
