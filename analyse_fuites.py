# analyse_fuites.py
# ------------------------------------------------------------
# Analyse globale + détection de fuites abonnées à partir des fichiers générés précédemment.
#
# Entrées attendues dans le même dossier que ce script :
# - profils_eau_15min_100_Ls.csv         (id_profil, heure, debit_Ls)
# - profils_eau_metadonnees_Ls.csv       (id_profil, ... , total_L_par_jour)
# - (a completer) compteur_distribution_15min.csv  (heure, debit_Ls)   -> calcule volume distribué
# - (a completer) compteur_distribution_journalier.csv (volume_L_jour) -> volume distribué direct
#
# Sorties :
# - bilan_global.csv (volumes abonnés, volume distribué, fuite globale)
# - diagnostic_fuites_abonnes.csv (moyenne & std nocturne, flags)
# - fuites_abonnes_graphique.png (courbes suspects avec zone 2–4h)
#
# ------------------------------------------------------------

import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ---------- Paramètres ----------
PAS_MINUTES = 15
PAS_SECONDES = PAS_MINUTES * 60  # 900 s
HEURE_DEBUT_NUIT = "02:00"
HEURE_FIN_NUIT   = "04:00"

# Seuils pour détection "plateau" nocturne (adapter si besoin)
SEUIL_DEBIT_MOYEN_LS = 0.0004     # ~34.6 L/j
SEUIL_STD_LS         = 0.0005    # variabilité très faible
SEUIL_DELTA_LS       = 0.0008    # max-min très faible

# Valeur de secours si aucun fichier compteur n’est présent :
VOLUME_DISTRIBUTION_LJ_FALLBACK = 50000.0  # L/j (exemple)

# ---------- Dossier du script ----------
try:
    DOSSIER = os.path.dirname(os.path.abspath(__file__))
except NameError:
    DOSSIER = os.getcwd()

print(f"[i] Dossier de travail : {DOSSIER}")

# ---------- Chargement des données abonnés ----------
chemin_series = os.path.join(DOSSIER, "profils_eau_15min_100_Ls.csv")
chemin_meta   = os.path.join(DOSSIER, "profils_eau_metadonnees_Ls.csv")

if not os.path.exists(chemin_series):
    raise FileNotFoundError(f"Fichier manquant : {chemin_series}")
if not os.path.exists(chemin_meta):
    raise FileNotFoundError(f"Fichier manquant : {chemin_meta}")

df = pd.read_csv(chemin_series)        # colonnes: id_profil, heure (HH:MM), debit_Ls
df_meta = pd.read_csv(chemin_meta)

# Assurer l’ordre chronologique des heures
ordre_heures = sorted(df["heure"].unique(),
                      key=lambda x: int(x.split(":")[0])*60 + int(x.split(":")[1]))
df["heure"] = pd.Categorical(df["heure"], categories=ordre_heures, ordered=True)
df = df.sort_values(["id_profil", "heure"], ignore_index=True)

# ---------- Volume total abonnés (L/j) ----------
volumes_abonnes_par_profil = df.groupby("id_profil")["debit_Ls"].sum() * PAS_SECONDES
volume_total_abonnes = float(volumes_abonnes_par_profil.sum())

# ---------- Volume distribué (L/j) : 3 cas possibles ----------
# 1) fichier 15 min (heure, debit_Ls) -> somme(q)*Δt
chemin_compteur_15 = os.path.join(DOSSIER, "compteur_distribution_15min.csv")
# 2) fichier journalier (volume_L_jour)
chemin_compteur_j  = os.path.join(DOSSIER, "compteur_distribution_journalier.csv")

if os.path.exists(chemin_compteur_15):
    df_comp = pd.read_csv(chemin_compteur_15)  # colonnes: heure, debit_Ls
    if not {"heure", "debit_Ls"}.issubset(df_comp.columns):
        raise ValueError("compteur_distribution_15min.csv doit contenir 'heure' et 'debit_Ls'")
    # ordonner les heures
    df_comp["heure"] = pd.Categorical(df_comp["heure"], categories=ordre_heures, ordered=True)
    df_comp = df_comp.sort_values("heure")
    volume_distribution_Lj = float(df_comp["debit_Ls"].sum() * PAS_SECONDES)
    source_compteur = "compteur_distribution_15min.csv"
elif os.path.exists(chemin_compteur_j):
    df_comp = pd.read_csv(chemin_compteur_j)  # colonne: volume_L_jour
    if "volume_L_jour" not in df_comp.columns or df_comp.empty:
        raise ValueError("compteur_distribution_journalier.csv doit contenir 'volume_L_jour'")
    volume_distribution_Lj = float(df_comp["volume_L_jour"].iloc[0])
    source_compteur = "compteur_distribution_journalier.csv"
else:
    volume_distribution_Lj = VOLUME_DISTRIBUTION_LJ_FALLBACK
    source_compteur = f"fallback ({VOLUME_DISTRIBUTION_LJ_FALLBACK} L/j)"

# ---------- Bilan global ----------
volume_fuite_global = volume_distribution_Lj - volume_total_abonnes

bilan = pd.DataFrame({
    "volume_distribution_Lj": [volume_distribution_Lj],
    "volume_total_abonnes_Lj": [volume_total_abonnes],
    "volume_fuite_global_Lj": [volume_fuite_global],
    "source_compteur": [source_compteur],
})
chemin_bilan = os.path.join(DOSSIER, "bilan_global.csv")
bilan.to_csv(chemin_bilan, index=False, encoding="utf-8")
print(f"[ok] Bilan global -> {chemin_bilan}")

# ---------- Détection fuites abonnées (2h–4h) ----------
periode_nuit = df["heure"].between(HEURE_DEBUT_NUIT, HEURE_FIN_NUIT, inclusive="left")

def stats_nocturnes(g):
    y = g["debit_Ls"].values
    return pd.Series({
        "debit_moyen_Ls": float(np.mean(y)),
        "debit_std_Ls": float(np.std(y, ddof=0)),
        "debit_min_Ls": float(np.min(y)),
        "debit_max_Ls": float(np.max(y)),
        "delta_Ls": float(np.max(y) - np.min(y)),
        "volume_nocturne_estime_Lj": float(np.mean(y) * 86400.0),
    })

analyse_nuit = (
    df.loc[periode_nuit]
      .groupby("id_profil")
      .apply(stats_nocturnes)
      .reset_index()
)

# Règle de décision : plateau constant et non négligeable
analyse_nuit["fuite_suspecte"] = (
    (analyse_nuit["debit_moyen_Ls"] > SEUIL_DEBIT_MOYEN_LS) &
    (analyse_nuit["debit_std_Ls"]   < SEUIL_STD_LS) &
    (analyse_nuit["delta_Ls"]       < SEUIL_DELTA_LS)
)

# Rattacher quelques métadonnées utiles si présentes
colonnes_meta_utiles = [c for c in ["id_profil","occupants","fuite_L_par_jour","total_L_par_jour"]
                        if c in df_meta.columns]
if "id_profil" not in df_meta.columns and "profile_id" in df_meta.columns:
    df_meta = df_meta.rename(columns={"profile_id":"id_profil"})
    if "total_L_par_jour" not in df_meta.columns and "total_L_par_day" in df_meta.columns:
        df_meta = df_meta.rename(columns={"total_L_par_day":"total_L_par_jour"})

diagnostic = analyse_nuit.merge(df_meta[colonnes_meta_utiles], on="id_profil", how="left")

chemin_diag = os.path.join(DOSSIER, "diagnostic_fuites_abonnes.csv")
diagnostic.to_csv(chemin_diag, index=False, encoding="utf-8")
print(f"[ok] Diagnostic fuites abonnés -> {chemin_diag}")

# ---------- Graphique des suspects ----------
suspects = diagnostic[diagnostic["fuite_suspecte"]].sort_values("debit_moyen_Ls", ascending=False)
ids_suspects = suspects["id_profil"].tolist()

plt.figure(figsize=(11, 6))

# nuage de tous les profils
for pid in df["id_profil"].unique():
    serie = df[df["id_profil"] == pid]["debit_Ls"].values
    plt.plot(range(len(ordre_heures)), serie, color="tab:blue", alpha=0.08)

# suspects en rouge
for pid in ids_suspects:
    serie = df[df["id_profil"] == pid]["debit_Ls"].values
    plt.plot(range(len(ordre_heures)), serie, color="tab:red", linewidth=2, label=f"Suspect {pid}")

# zone 2–4h
idx_ticks = list(range(0, len(ordre_heures), 8))
plt.xticks(ticks=idx_ticks, labels=[ordre_heures[i] for i in idx_ticks], rotation=45)
xmin = ordre_heures.index(HEURE_DEBUT_NUIT) if HEURE_DEBUT_NUIT in ordre_heures else 0
xmax = ordre_heures.index(HEURE_FIN_NUIT)   if HEURE_FIN_NUIT   in ordre_heures else int(2*60/PAS_MINUTES)
plt.axvspan(xmin, xmax, color="lightgray", alpha=0.3, label="Plage 02:00–04:00")

plt.xlabel("Heure")
plt.ylabel("Débit (L/s)")
plt.title("Détection de fuites abonnées (plateau 02:00–04:00)")
if ids_suspects:
    plt.legend(fontsize=8)
plt.tight_layout()
chemin_fig = os.path.join(DOSSIER, "fuites_abonnes_graphique.png")
plt.savefig(chemin_fig, dpi=160, bbox_inches="tight")
plt.show()
print(f"[ok] Graphique -> {chemin_fig}")

# ---------- Récap console ----------
print("\n=== RÉCAP ===")
print(f"- Volume distribué (source={source_compteur}) : {volume_distribution_Lj:,.0f} L/j")
print(f"- Somme volumes abonnés : {volume_total_abonnes:,.0f} L/j")
print(f"- Fuite globale estimée : {volume_fuite_global:,.0f} L/j")
print(f"- Abonnés suspects : {suspects.shape[0]} / {df['id_profil'].nunique()}")
if suspects.shape[0] > 0:
    aff = suspects[["id_profil","debit_moyen_Ls","debit_std_Ls","delta_Ls","volume_nocturne_estime_Lj"]]
    print(aff.to_string(index=False))
