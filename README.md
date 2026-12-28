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
| `copy-path.py` | Clic droit → Copier le chemin (complet, nom seul, pour le terminal) |
| `open-in-code.py` | Clic droit → Ouvrir dans VS Code |
| `new-file.py` | Clic droit sur le fond → Nouveau fichier vide, puis son nom |
| `image-actions.py` | Clic droit → Modifier l'image : convertir, réduire, pivoter, retirer les métadonnées |
| `checksum.py` | Clic droit → Somme de contrôle, comparée à celle du presse-papiers |
| `color-tags.py` | Clic droit → Étiquettes de couleur, et leur colonne |
| `find-by-color.py` | Clic droit sur le fond → Rechercher par couleur (demande `color-tags.py`) |
| `more-columns.py` | Colonnes Dimensions, Durée et Git |
| `folder-size.py` | Colonne Taille réelle, pour les dossiers |
| `smb-anonymous.py` | Partages SMB ouverts en anonyme : la question n'est plus posée les fois suivantes |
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

## Mise à jour et désinstallation

Après une modification des fichiers, `nautilus -q` suffit.

Pour retirer une extension, supprimer son lien, puis relancer Nautilus :

```sh
rm ~/.local/share/nautilus-python/extensions/status-bar.py
```

Les raccourcis choisis sont dans `~/.config/nautilus-plus/shortcuts.json`, l'état de la barre latérale dans `sidebar.json`, celui du panneau d'aperçu dans `preview-panel.json` et les partages anonymes dans `smb-anonymous.json`, au même endroit. Les étiquettes sont dans les fichiers eux-mêmes (attribut `user.xdg.tags`).

## Si quelque chose ne marche pas

Certaines fonctions s'appuient sur l'interface interne de Nautilus, qui peut changer d'une version à l'autre : la barre d'état, les aperçus et leur panneau, la barre latérale réduite, les partages anonymes, les raccourcis, Retour arrière, le nouveau fichier vide et la colonne Taille réelle. Pour voir les erreurs :

```sh
nautilus -q
nautilus
```

Elles s'affichent dans le terminal.

## Licence

Nautilus Plus est un logiciel libre, distribué selon les termes de la licence publique générale GNU (GPL), version 3 ou, à votre choix, toute version ultérieure. Il est fourni sans aucune garantie. Le texte complet est dans le fichier [LICENSE](LICENSE).
