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
from twilio.rest import Client
from dotenv import load_dotenv

load_dotenv()

ACCOUNT_SID = os.getenv("TWILIO_SID")
AUTH_TOKEN = os.getenv("TWILIO_TOKEN")
TWILIO_NUM = os.getenv("TWILIO_NUM")
TEL_DEST = os.getenv("TEL_DEST")


# ---- TWILIO (chargement .env robuste + vérifs) ----
import os
from pathlib import Path
from dotenv import load_dotenv
from twilio.rest import Client

# .env placé à côté de ce script, où qu'il soit lancé
DOTENV_PATH = Path(__file__).with_name(".env")
load_dotenv(dotenv_path=DOTENV_PATH, override=True)

ACCOUNT_SID = os.getenv("TWILIO_SID")
AUTH_TOKEN  = os.getenv("TWILIO_TOKEN")
TWILIO_NUM  = os.getenv("TWILIO_NUM")
TEL_DEST    = os.getenv("TEL_DEST")

def _mask(s):
    return (s[:4] + "…" + s[-4:]) if s and len(s) > 8 else str(s)

print("[TWILIO CHECK] .env:", DOTENV_PATH)
print("[TWILIO CHECK] SID:", _mask(ACCOUNT_SID), "TOKEN:", _mask(AUTH_TOKEN),
      "FROM:", TWILIO_NUM, "TO:", TEL_DEST)

if not ACCOUNT_SID or not AUTH_TOKEN:
    raise RuntimeError(
        "Identifiants Twilio manquants. Vérifie ton fichier .env et les clés "
        "TWILIO_SID / TWILIO_TOKEN / TWILIO_NUM / TEL_DEST."
    )

client_sms = Client(ACCOUNT_SID, AUTH_TOKEN)

def envoyer_sms(message: str):
    try:
        resp = client_sms.messages.create(
            body=message,
            from_=TWILIO_NUM,
            to=TEL_DEST
        )
        print(f"[SMS envoyé] SID={resp.sid}")
    except Exception as e:
        print("[ERREUR SMS]", e)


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

def analyser_consommateurs_amont(df_series, pas_secondes, seuil_gros_conso_Lj=500.0):
    """
    Calcule, pour chaque abonné :
      - volume_journalier_L (somme(q*Δt))
      - debit_max_Ls (utile pour repérer des profils atypiques)
      - drapeau gros_consommateur (volume_journalier_L > seuil)
    Retourne un DataFrame par id_profil.
    """
    vol_j = (df_series.groupby("id_profil")["debit_Ls"].sum() * pas_secondes).rename("volume_journalier_L")
    qmax  = df_series.groupby("id_profil")["debit_Ls"].max().rename("debit_max_Ls")
    amont = pd.concat([vol_j, qmax], axis=1).reset_index()
    amont["gros_consommateur"] = amont["volume_journalier_L"] > seuil_gros_conso_Lj
    return amont

# Assurer l’ordre chronologique des heures
ordre_heures = sorted(df["heure"].unique(),
                      key=lambda x: int(x.split(":")[0])*60 + int(x.split(":")[1]))
df["heure"] = pd.Categorical(df["heure"], categories=ordre_heures, ordered=True)
df = df.sort_values(["id_profil", "heure"], ignore_index=True)

amont = analyser_consommateurs_amont(df, PAS_SECONDES, seuil_gros_conso_Lj=500.0)
chemin_amont = os.path.join(DOSSIER, "consommateurs_amont.csv")
amont.to_csv(chemin_amont, index=False, encoding="utf-8")
print(f"[ok] Analyse amont consommateurs -> {chemin_amont}")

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
    if y.size == 0:
        return pd.Series({
            "debit_moyen_Ls": np.nan,
            "debit_med_Ls":   np.nan,
            "debit_std_Ls":   np.nan,
            "debit_min_Ls":   np.nan,
            "debit_max_Ls":   np.nan,
            "delta_Ls":       np.nan,
            "volume_nocturne_estime_Lj": np.nan,   # sur base moyenne
            "fuite_estimee_Lj_min":      np.nan,   # sur base min
            "fuite_estimee_Lj_med":      np.nan,   # sur base médiane
        })
    mean = float(np.mean(y))
    med  = float(np.median(y))
    mn   = float(np.min(y))
    mx   = float(np.max(y))
    std  = float(np.std(y, ddof=0))
    dlt  = mx - mn
    return pd.Series({
        "debit_moyen_Ls": mean,
        "debit_med_Ls":   med,
        "debit_std_Ls":   std,
        "debit_min_Ls":   mn,
        "debit_max_Ls":   mx,
        "delta_Ls":       dlt,
        "volume_nocturne_estime_Lj": mean * 86400.0,
        "fuite_estimee_Lj_min":      mn   * 86400.0,   # estimation “conservatrice”
        "fuite_estimee_Lj_med":      med  * 86400.0,   # estimation “robuste”
    })

analyse_nuit = (
    df.loc[periode_nuit]
      .groupby("id_profil")
      .apply(stats_nocturnes)
      .reset_index()
)

# Règle de décision : plateau constant ET significatif
analyse_nuit["fuite_suspecte"] = (
    (analyse_nuit["debit_moyen_Ls"] > SEUIL_DEBIT_MOYEN_LS) &
    (analyse_nuit["debit_std_Ls"]   < SEUIL_STD_LS) &
    (analyse_nuit["delta_Ls"]       < SEUIL_DELTA_LS)
)

# Choix de l'estimation publiée : on prend le MIN nocturne (conservateur)
analyse_nuit["volume_fuite_journalier_L"] = analyse_nuit["fuite_estimee_Lj_min"].fillna(0.0)


# Rattacher métadonnées existantes
colonnes_meta_utiles = [c for c in ["id_profil","occupants","fuite_L_par_jour","total_L_par_jour"]
                        if c in df_meta.columns]
if "id_profil" not in df_meta.columns and "profile_id" in df_meta.columns:
    df_meta = df_meta.rename(columns={"profile_id":"id_profil"})
    if "total_L_par_jour" not in df_meta.columns and "total_L_par_day" in df_meta.columns:
        df_meta = df_meta.rename(columns={"total_L_par_day":"total_L_par_jour"})

# Merge final : nocturne + amont + meta
diagnostic = (
    analyse_nuit
    .merge(amont, on="id_profil", how="left")                # ajoute volume_journalier & gros_consommateur
    .merge(df_meta[colonnes_meta_utiles], on="id_profil", how="left")
)

# Tri pour lecture (suspects d'abord, puis volume_fuite décroissant)
diagnostic = diagnostic.sort_values(
    by=["fuite_suspecte", "volume_fuite_journalier_L", "volume_journalier_L"],
    ascending=[False, False, False]
)

somme_fuites_abonnes_Lj = float(diagnostic["volume_fuite_journalier_L"].sum())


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

# --- Affichages synthétiques demandés ---
print("\n=== RÉCAP ABONNÉS SUSPECTS (fuite) ===")
suspects = diagnostic[diagnostic["fuite_suspecte"]]
if suspects.empty:
    print("Aucun abonné suspect selon les seuils actuels.")
else:
    cols = ["id_profil","volume_fuite_journalier_L","debit_min_Ls","debit_med_Ls","debit_std_Ls","delta_Ls"]
    cols = [c for c in cols if c in suspects.columns]
    print(suspects[cols].to_string(index=False, float_format=lambda x: f"{x:,.2f}"))

print("\n=== GROS CONSOMMATEURS (> 500 L/j) ===")
gros = diagnostic[diagnostic.get("gros_consommateur", False) == True]
if gros.empty:
    print("Aucun gros consommateur selon le seuil.")
else:
    cols = ["id_profil","volume_journalier_L","volume_fuite_journalier_L"]
    cols = [c for c in cols if c in gros.columns]
    print(gros[cols].sort_values("volume_journalier_L", ascending=False).to_string(
        index=False, float_format=lambda x: f"{x:,.0f}"))


# ---------- Récap console ----------
print("\n=== RÉCAP ===")
print(f"- Volume distribué (source={source_compteur}) : {volume_distribution_Lj:,.0f} L/j")
print(f"- Somme volumes abonnés : {volume_total_abonnes:,.0f} L/j")

# Fuite globale réseau (distribution - abonnés)
print(f"- Fuite globale estimée (réseau) : {volume_fuite_global:,.0f} L/j")

# Fuites abonnées (somme des min nocturnes)
print(f"- Somme des fuites abonnées estimées (min nocturne) : {somme_fuites_abonnes_Lj:,.0f} L/j")

# Liste des abonnés suspectés + leur fuite (tri décroissant)
suspects = diagnostic[diagnostic["fuite_suspecte"]].copy()
suspects = suspects.sort_values("volume_fuite_journalier_L", ascending=False)

print("\n=== FUITES PAR ABONNÉ (min nocturne) ===")

suspects = diagnostic[diagnostic["fuite_suspecte"] == True].copy()

if suspects.empty:
    print("Aucun abonné suspect selon les seuils actuels.")
else:
    cols = ["id_profil","volume_fuite_journalier_L","debit_min_Ls","debit_med_Ls","debit_std_Ls","delta_Ls"]
    cols = [c for c in cols if c in suspects.columns]

    table = suspects[cols].sort_values("volume_fuite_journalier_L", ascending=False).copy()

    table["volume_fuite_journalier_L"] = table["volume_fuite_journalier_L"].apply(lambda v: f"{v:,.0f}")
    table["debit_min_Ls"] = table["debit_min_Ls"].apply(lambda v: f"{v:.5f}")

    print(table.to_string(index=False))

# Gros consommateurs > 500 L/j (utilise l'analyse amont)
print("\n=== GROS CONSOMMATEURS (> 500 L/j) ===")

if "gros_consommateur" in diagnostic.columns and "volume_journalier_L" in diagnostic.columns:
    gros = diagnostic[diagnostic["gros_consommateur"] == True].copy()

    if gros.empty:
        print("Aucun gros consommateur selon le seuil.")
    else:
        cols = ["id_profil","volume_journalier_L","volume_fuite_journalier_L"]
        cols = [c for c in cols if c in gros.columns]

        table = gros[cols].sort_values("volume_journalier_L", ascending=False).copy()
        table["volume_journalier_L"] = table["volume_journalier_L"].apply(lambda v: f"{v:,.0f}")

        if "volume_fuite_journalier_L" in table.columns:
            table["volume_fuite_journalier_L"] = table["volume_fuite_journalier_L"].apply(lambda v: f"{v:,.0f}")

        print(table.to_string(index=False))
else:
    print("⚠ Analyse amont manquante.")

for _, row in suspects.iterrows():
    msg = (
        f"⚠ Fuite abonné {int(row['id_profil'])}\n"
        f"Estimation : {row['volume_fuite_journalier_L']:.0f} L/j\n"
        f"Min nocturne : {row['debit_min_Ls']:.5f} L/s"
    )
    envoyer_sms(msg)

