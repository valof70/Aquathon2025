# Aquathon 2025
## Simulation des consommations d’eau journalières pour la commune du Puid.
- Génération de profils de 100 abonnés en L/s pour une consommation moyenne de 90m3/an
    - définition du nombre d'abonnés
    - pas de temps de la création des consomations
    - volume de consomation cible journalière
- Mise en oeuvre d'une consomation cohérente avec 3 pics journaliers sous forme de gaussienne
- Création d'un bruit pour simuler les consomations les plus faibles qui seront réduit en periode de nuit pour plus de cohérence
- réalisation d'a-coups pour simuler des petites consommation (lave linge, arrosage ect...)
- Création dans ces consommateur de 5 fuite aléatoir entre 50 et 500 L/j
- Affichage de graphique :
    - 8 profiles de consomation type
    - les 100 profiles de consommation associé à la moyenne
    - les 5 profile intégrant des fuites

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
- Réalisation de la somme des consommation des abonnées sur la journée et la somme des volume mis en distribution
- Identification du volume de fuite par abonnée
- Identification des gros consomamteur '(remplissage de piscine ) 
- Envoie de SMS via Twilio pour les problématique de fuite par abonnés
