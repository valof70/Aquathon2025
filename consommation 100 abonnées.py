# Génération de 100 profils d'eau en L/s
# Recalage global à 90 m³/an (~247 L/j). Fond nocturne 00:00–05:00 sans pics significatifs.


import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
import os


# Répertoire du script (.py)
dossier_script = os.path.dirname(os.path.abspath(__file__))

np.random.seed(42)

# --- Paramètres globaux ---
nb_profils = 100
pas_minutes = 15
pas_secondes = pas_minutes * 60               # 900 s
points_par_jour = int(24 * 60 / pas_minutes)  # 96
heures_str = [
    (datetime(2000, 1, 1) + timedelta(minutes=i * pas_minutes)).strftime("%H:%M")
    for i in range(points_par_jour)
]
cible_moyenne_L_par_jour = 90000.0 / 365.0    # ~247 L/j (≈ 90 m³/an)

# --- Utilitaires ---
def gaussienne(x, mu, sigma):
    return np.exp(-0.5 * ((x - mu) / sigma) ** 2)

def creer_profil_debit(indices_temps):
    """
    Crée un profil journalier en DEBIT (L/s) avant recalage global.
    - Pics matin/midi/soir (supprimés la nuit)
    - À-coups hors nuit
    - Fond nocturne 00:00–05:00 faible mais non nul
    - Volume journalier brut = occupants × L/hab/j
    """
    # Heures
    heures = np.array(indices_temps) * (pas_minutes / 60.0)
    nuit = (heures >= 0.0) & (heures < 5.0)

    # Pics (centrage et largeurs)
    mu_matin = np.random.normal(7.0, 0.4)
    mu_midi  = np.random.normal(12.5, 0.3)
    mu_soir  = np.random.normal(19.0, 0.5)
    sigma_matin = np.random.uniform(0.6, 1.0)
    sigma_midi  = np.random.uniform(0.4, 0.8)
    sigma_soir  = np.random.uniform(0.7, 1.2)

    # Base (fond) : plus faible la nuit
    base_jour = np.random.uniform(0.02, 0.05)
    base_nuit = np.random.uniform(0.005, 0.020)   # fond très faible mais non nul
    base = np.where(nuit, base_nuit, base_jour)

    # Pics gaussiens 
    pics = (
        np.random.uniform(0.7, 1.3) * 0.9 * gaussienne(heures, mu_matin, sigma_matin) +
        np.random.uniform(0.6, 1.2) * 0.5 * gaussienne(heures, mu_midi,  sigma_midi)  +
        np.random.uniform(0.9, 1.4) * 1.2 * gaussienne(heures, mu_soir,  sigma_soir)
    )
   

    relatif = base + pics

    # À-coups (jamais la nuit)
    nb_coups = np.random.randint(2, 6)
    for _ in range(nb_coups):
        # tirer un centre hors nuit
        while True:
            centre = np.random.randint(0, points_par_jour)
            h_c = centre * (pas_minutes / 60.0)
            if not (0.0 <= h_c < 5.0):
                break
        largeur_pts = np.random.randint(1, 3)   # 1–2 pas (15–30 min)
        hauteur = np.random.uniform(0.1, 0.3)   # modéré
        debut = max(0, centre - largeur_pts)
        fin = min(points_par_jour, centre + largeur_pts + 1)
        relatif[debut:fin] += hauteur

    # Bruit (réduit la nuit)
    bruit = np.random.normal(0, 0.1, size=points_par_jour)
    bruit[nuit] = np.random.normal(0, 0.02, size=nuit.sum())
    relatif = np.clip(relatif + bruit, 0, None)

    # Volume journalier brut via occupants × L/hab/j
    occupants = int(np.random.choice([1, 2, 3, 4, 5], p=[0.18, 0.32, 0.26, 0.18, 0.06]))
    litres_par_hab_jour = float(np.clip(np.random.normal(94, 15), 70, 140))
    total_L_par_jour = float(occupants * litres_par_hab_jour)

    # Mise à l’échelle en litres par PAS puis conversion en L/s
    litres_par_pas = (relatif / relatif.sum()) * total_L_par_jour
    debit_Ls = litres_par_pas / pas_secondes  # convertir en L/s

    meta = {
        "occupants": occupants,
        "litres_par_hab_jour": litres_par_hab_jour,
        "total_L_par_jour": total_L_par_jour,
        "mu_matin_h": float(mu_matin),
        "mu_midi_h": float(mu_midi),
        "mu_soir_h": float(mu_soir),
    }
    return debit_Ls, meta

def generer_profils(nb):
    lignes, metas = [], []
    for pid in range(1, nb + 1):
        q_Ls, meta = creer_profil_debit(np.arange(points_par_jour))
        metas.append({"id_profil": pid, **meta})
        for t_idx, h in enumerate(heures_str):
            lignes.append({
                "id_profil": pid,
                "heure": h,
                "debit_Ls": float(q_Ls[t_idx]),
            })
    return pd.DataFrame(lignes), pd.DataFrame(metas)

def recaler_moyenne_globale(df_series, df_meta, cible_moyenne_L_j):
    """
    Recale les débits (L/s) par un facteur pour atteindre la moyenne cible (L/j/foyer).
    Intégration du débit: volume = ∑ q * Δt (Δt = pas_secondes).
    """
    # Volumes/j actuels par profil (en L/j)
    volumes_actuels = (
        df_series.groupby("id_profil")["debit_Ls"].sum() * pas_secondes
    )
    moyenne_actuelle = float(volumes_actuels.mean())
    facteur = cible_moyenne_L_j / moyenne_actuelle

    df_series = df_series.copy()
    df_series["debit_Ls"] *= facteur

    # Mettre à jour les totaux/j en L dans la meta
    volumes_nouveaux = (
        df_series.groupby("id_profil")["debit_Ls"].sum() * pas_secondes
    ).rename("total_L_par_jour")
    df_meta = df_meta.drop(columns=["total_L_par_jour"]).merge(volumes_nouveaux, on="id_profil")

    return df_series, df_meta, facteur, moyenne_actuelle

def appliquer_fuites(df_series, df_meta, nb_fuites=5, min_Lj=50.0, max_Lj=500.0, seed=None):
    """
    Ajoute des fuites constantes (L/j) sur nb_fuites branchements.
    - df_series: DataFrame tidy avec colonnes (id_profil, heure, debit_Ls)
    - df_meta  : métadonnées par id_profil (contiendra la colonne fuite_L_par_jour)
    Retourne: (df_series_mod, df_meta_mod, df_fuites)
    """
    rng = np.random.default_rng(seed)
    ids = df_series["id_profil"].unique()
    if nb_fuites > len(ids):
        nb_fuites = len(ids)

    # Tirage des profils fuyards et des volumes de fuite (L/j)
    profils_fuites = rng.choice(ids, size=nb_fuites, replace=False)
    fuite_Lj = rng.uniform(min_Lj, max_Lj, size=nb_fuites)

    # Convertir en L/s (constante sur chaque pas)
    fuite_Ls = fuite_Lj / 86400.0  # 24*3600

    # Mapping id_profil -> fuite_Ls
    fuite_map = {int(pid): float(q) for pid, q in zip(profils_fuites, fuite_Ls)}

    # Appliquer à la série (ajout constant 24/7)
    df_series = df_series.copy()
    df_series["debit_Ls"] = df_series["debit_Ls"] + df_series["id_profil"].map(fuite_map).fillna(0.0)

    # Recalculer les totaux journaliers (L/j) après ajout des fuites
    totaux = (df_series.groupby("id_profil")["debit_Ls"].sum() * pas_secondes).rename("total_L_par_jour")

    # Marquer les fuites dans les métadonnées
    df_meta = df_meta.copy()
    df_meta["fuite_L_par_jour"] = df_meta["id_profil"].map({int(pid): float(v) for pid, v in zip(profils_fuites, fuite_Lj)}).fillna(0.0)
    df_meta = df_meta.drop(columns=["total_L_par_jour"]).merge(totaux, on="id_profil")

    # Tableau des fuites appliquées
    df_fuites = pd.DataFrame({
        "id_profil": profils_fuites,
        "fuite_L_par_jour": fuite_Lj,
        "fuite_Ls_constante": fuite_Ls
    })

    return df_series, df_meta, df_fuites

def tracer_apercu(df_series, nb_profils_total, chemin_img):
    plt.figure(figsize=(10, 6))
    ids = np.random.choice(range(1, nb_profils_total + 1), size=8, replace=False)
    for pid in ids:
        y = df_series[df_series["id_profil"] == pid]["debit_Ls"].values
        plt.plot(range(points_par_jour), y, alpha=0.9, label=f"Profil {pid}")
    ticks = list(range(0, points_par_jour, 8))
    plt.xticks(ticks=ticks, labels=[heures_str[i] for i in ticks], rotation=45)
    plt.xlabel("Heure")
    plt.ylabel("Débit (L/s)")
    plt.title("Profils journaliers consomation (8 sur 100) – Débit en L/s")
    plt.legend(ncol=2, fontsize=8)
    plt.tight_layout()
    plt.savefig(chemin_img, dpi=160, bbox_inches="tight")
    plt.show()

def tracer_apercu1(df_series, nb_profils_total, chemin_img1):
    plt.figure(figsize=(10, 6))

    # Tracer les 100 profils
    for pid in range(1, nb_profils + 1):
        serie = df_series[df_series["id_profil"] == pid]["debit_Ls"].values
        plt.plot(range(points_par_jour), serie, color="royalblue", alpha=0.15)

    # Option : afficher aussi la moyenne (profil moyen des 100)
    profil_moyen = df_series.groupby("heure")["debit_Ls"].mean().values
    plt.plot(range(points_par_jour), profil_moyen, color="red", linewidth=2, label="Profil moyen")

    # Mise en forme
    ticks = list(range(0, points_par_jour, 8))
    plt.xticks(ticks=ticks, labels=[heures_str[i] for i in ticks], rotation=45)
    plt.xlabel("Heure")
    plt.ylabel("Débit (L/s)")
    plt.title("Profils journaliers d'eau - 100 foyers (L/s)")
    plt.legend()
    plt.tight_layout()
    plt.savefig(chemin_img1, dpi=160, bbox_inches="tight")
    plt.grid(True)
    plt.show()

def tracer_fuite(df, nb_profils_total, chemin_img2):
    plt.figure(figsize=(10,6))

    # Tous les profils (en bleu clair)
    for pid in range(1, nb_profils + 1):
        serie = df[df["id_profil"] == pid]["debit_Ls"].values
        plt.plot(range(points_par_jour), serie, color="royalblue", alpha=0.1)

    # Profils fuyards (en rouge plus épais)
    for pid in df_fuites["id_profil"]:
        serie = df[df["id_profil"] == pid]["debit_Ls"].values
        plt.plot(range(points_par_jour), serie, color="red", linewidth=2, label=f"Fuite profil {pid}")

        # Ligne horizontale du débit de fuite constant
        fuite_constante = float(df_fuites[df_fuites["id_profil"] == pid]["fuite_Ls_constante"])
        plt.hlines(fuite_constante, 0, points_par_jour-1, color="orange", linestyle="--", linewidth=1)

    # Profil moyen pour référence
    profil_moyen = df.groupby("heure")["debit_Ls"].mean().values
    plt.plot(range(points_par_jour), profil_moyen, color="black", linewidth=2, label="Profil moyen (sans fuite)")

    # Axes et titres
    ticks = list(range(0, points_par_jour, 8))
    plt.xticks(ticks=ticks, labels=[heures_str[i] for i in ticks], rotation=45)
    plt.xlabel("Heure")
    plt.ylabel("Débit (L/s)")
    plt.title("Profils journaliers d'eau (100 foyers dont 5 avec fuites)")
    plt.legend(fontsize=8)
    plt.grid(True)
    plt.tight_layout()
    plt.savefig(chemin_img2, dpi=160, bbox_inches="tight")
    plt.show()

# --- Génération, recalage, export à ~247 L/j (90 m³/an) ---
df, df_meta = generer_profils(nb_profils)
df, df_meta, facteur_recalage, moyenne_avant_Lj = recaler_moyenne_globale(
    df, df_meta, cible_moyenne_L_par_jour
)

# --- Ajout des fuites sur 5 branchements (50–500 L/j) ---
df, df_meta, df_fuites = appliquer_fuites(df, df_meta, nb_fuites=5, min_Lj=50.0, max_Lj=500.0, seed=123)

# Exports (dans le dossier courant)
chemin_series = os.path.join(dossier_script, "profils_eau_15min_100_Ls.csv")
chemin_meta   = os.path.join(dossier_script, "profils_eau_metadonnees_Ls.csv")
chemin_plot   = os.path.join(dossier_script, "profils_eau_echantillon_Ls.png")
chemin_plot2  = os.path.join(dossier_script, "profils_eau_moyenne.png")
chemin_fuite  = os.path.join(dossier_script, "profils_eau_fuite.png")
df.to_csv(chemin_series, index=False, encoding="utf-8")
df_meta.to_csv(chemin_meta, index=False, encoding="utf-8")
tracer_apercu(df, nb_profils, chemin_plot)
tracer_apercu1(df, nb_profils, chemin_plot2)
tracer_fuite(df, nb_profils, chemin_fuite)

# Contrôles : re-calcul de la moyenne en L/j depuis L/s
moyenne_apres_Lj = float((df.groupby("id_profil")["debit_Ls"].sum() * pas_secondes).mean())

print("\n--- Contrôles ---")
print(f"Moyenne avant recalage : {moyenne_avant_Lj:.2f} L/j")
print(f"Facteur de recalage    : {facteur_recalage:.3f}")
print(f"Moyenne après recalage : {moyenne_apres_Lj:.2f} L/j (cible ~{cible_moyenne_L_par_jour:.2f})")
print(f"CSV séries : {chemin_series}")
print(f"CSV métad. : {chemin_meta}")
print(f"Graphique  : {chemin_plot}")
print(f"Graphique  : {chemin_plot2}")
print(f"Graphique  : {chemin_fuite}")
