# Aquathon 2025
## Simulation des consommations d’eau journalières pour la commune du Puid.
- Génération de profils de 100 abonnés en L/s pour une consommation moyenne de 90m3/an
- Mise en oeuvre d'une consomation cohérente avec 3 pics journaliers
- Création dans ces consommateur de 5 fuite aléatoir entre 50 et 500 L/j
- Affichage de graphique 

## Analyse des consommations d’eau journalières et détection de fuites abonnées et communale
- importation des fichiers abonnés et de ditribution
- Calcul du débit de fuite communal
- Réalisation d'un tris pour trouver les fuites chez les abonnés, trois critère cumulé obligatoire
    - Analyse entre 2h et 4h
    - Choix du débit moyen minimal
    - Choix de l'écart type le plus bas
    - Choix du delta max pour disciminer les grosses consomations de nuit
- Cration d'un graphique qui affiche les consommateur les plus faible
- Affiche le débit de fuite de la communes
