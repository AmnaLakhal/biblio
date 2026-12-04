from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Optional
from bson import ObjectId
from bson.errors import InvalidId
import os
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from pymongo import MongoClient

app = FastAPI(title="Bibliothèque API - MongoDB")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MONGO_URL = os.getenv("MONGO_URL", "mongodb+srv://lakhalamna162_db_user:DBuj0Za22rKDOAZV@biblioflow-cluster.e3zhzzg.mongodb.net/biblioflow?retryWrites=true&w=majority")
client = MongoClient(MONGO_URL)
client = MongoClient(MONGO_URL)
client = MongoClient(MONGO_URL)
MONGO_URL = os.getenv("MONGO_URL", "mongodb+srv://lakhalamna162_db_user:DBuj0Za22rKDOAZV@biblioflow-cluster.e3zhzzg.mongodb.net/biblioflow?retryWrites=true&w=majority")
client = MongoClient(MONGO_URL)
client = MongoClient(MONGO_URL)
client = MongoClient(MONGO_URL)
db = client["bibliotheque_db"]
livres_col = db["livres"]
emprunts_col = db["emprunts"]
abonnes_col = db["abonnes"]

ANNEE_MIN = 1450


def verifier_annee(annee: int) -> int:
    annee_max = datetime.now().year
    if annee < ANNEE_MIN or annee > annee_max:
        raise ValueError(f"L'année doit être comprise entre {ANNEE_MIN} et {annee_max}")
    return annee


class LivreCreate(BaseModel):
    titre: str = Field(..., min_length=1)
    auteur: str = Field(..., min_length=1)
    categorie: str = Field(..., min_length=1)
    annee: int
    disponible: bool = True
    exemplaires: int = Field(default=1, ge=0)

    @field_validator("annee")
    @classmethod
    def valider_annee(cls, v: int) -> int:
        return verifier_annee(v)


class LivreUpdate(BaseModel):
    titre: Optional[str] = None
    auteur: Optional[str] = None
    categorie: Optional[str] = None
    annee: Optional[int] = None
    disponible: Optional[bool] = None
    exemplaires: Optional[int] = Field(default=None, ge=0)

    @field_validator("annee")
    @classmethod
    def valider_annee(cls, v: Optional[int]) -> Optional[int]:
        if v is None:
            return v
        return verifier_annee(v)


class AbonneCreate(BaseModel):
    nom_complet: str = Field(..., min_length=2)
    email: str = Field(default="", max_length=120)
    telephone: str = Field(default="", max_length=40)
    type_abonnement: str = Field(default="Étudiant")
    duree_mois: int = Field(default=12, ge=1, le=60)


class EmpruntRequest(BaseModel):
    emprunteur: str = Field(default="Lecteur", min_length=1)
    abonne_id: Optional[str] = None


def parse_object_id(item_id: str) -> ObjectId:
    try:
        return ObjectId(item_id)
    except InvalidId:
        raise HTTPException(status_code=400, detail="ID MongoDB invalide")


def generer_code_carte() -> str:
    annee = datetime.now(timezone.utc).year
    prefixe = f"BIB-{annee}-"
    dernier = abonnes_col.find_one(
        {"code_carte": {"$regex": f"^{prefixe}"}},
        sort=[("code_carte", -1)],
    )
    seq = 1
    if dernier and dernier.get("code_carte"):
        try:
            seq = int(dernier["code_carte"].split("-")[-1]) + 1
        except ValueError:
            seq = abonnes_col.count_documents({}) + 1
    return f"{prefixe}{seq:04d}"


def est_abonne_actif(doc: dict) -> bool:
    exp_str = doc.get("date_expiration")
    if not exp_str:
        return True
    try:
        exp_dt = datetime.fromisoformat(exp_str)
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=timezone.utc)
        return exp_dt >= datetime.now(timezone.utc)
    except ValueError:
        return True


def serialize_livre(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "titre": doc.get("titre"),
        "auteur": doc.get("auteur"),
        "categorie": doc.get("categorie"),
        "annee": doc.get("annee"),
        "disponible": doc.get("disponible"),
        "exemplaires": doc.get("exemplaires"),
    }


def serialize_abonne(doc: dict) -> dict:
    actif = est_abonne_actif(doc)
    return {
        "id": str(doc["_id"]),
        "code_carte": doc.get("code_carte"),
        "nom_complet": doc.get("nom_complet"),
        "email": doc.get("email", ""),
        "telephone": doc.get("telephone", ""),
        "type_abonnement": doc.get("type_abonnement", "Étudiant"),
        "date_inscription": doc.get("date_inscription"),
        "date_expiration": doc.get("date_expiration"),
        "actif": actif,
        "emprunts_en_cours": doc.get("emprunts_en_cours", 0),
        "total_emprunts": doc.get("total_emprunts", 0),
    }


def serialize_emprunt(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "livre_id": doc.get("livre_id"),
        "abonne_id": doc.get("abonne_id"),
        "code_carte": doc.get("code_carte"),
        "titre": doc.get("titre"),
        "emprunteur": doc.get("emprunteur"),
        "action": doc.get("action"),
        "date": doc.get("date"),
    }


@app.get("/")
def root():
    ui_path = Path(__file__).parent / "index.html"
    if ui_path.exists():
        return FileResponse(ui_path)
    return {"message": "API Bibliothèque prête", "docs": "/docs"}


@app.get("/stats")
def statistiques():
    total_titres = livres_col.count_documents({})
    disponibles_titres = livres_col.count_documents({"disponible": True, "exemplaires": {"$gt": 0}})

    agg_ex = list(livres_col.aggregate([
        {"$group": {"_id": None, "total_exemplaires": {"$sum": {"$ifNull": ["$exemplaires", 0]}}}}
    ]))
    total_exemplaires = agg_ex[0]["total_exemplaires"] if agg_ex else 0

    categories_docs = list(livres_col.aggregate([
        {
            "$group": {
                "_id": {"$ifNull": ["$categorie", "Non classé"]},
                "titres": {"$sum": 1},
                "exemplaires": {"$sum": {"$ifNull": ["$exemplaires", 0]}},
            }
        },
        {"$sort": {"titres": -1, "_id": 1}},
    ]))
    par_categorie = [
        {
            "categorie": c["_id"],
            "titres": c["titres"],
            "exemplaires": c["exemplaires"],
        }
        for c in categories_docs
    ]

    tous_abonnes = list(abonnes_col.find({}))
    total_abonnes = len(tous_abonnes)
    abonnes_actifs = sum(1 for a in tous_abonnes if est_abonne_actif(a))

    total_emprunts = emprunts_col.count_documents({"action": "EMPRUNT"})
    total_retours = emprunts_col.count_documents({"action": "RETOUR"})

    return {
        "total_titres": total_titres,
        "disponibles_titres": disponibles_titres,
        "total_exemplaires": total_exemplaires,
        "total_emprunts": total_emprunts,
        "total_retours": total_retours,
        "total_abonnes": total_abonnes,
        "abonnes_actifs": abonnes_actifs,
        "par_categorie": par_categorie,
    }


@app.get("/abonnes")
def lister_abonnes(q: Optional[str] = None):
    filtre = {}
    if q and q.strip():
        motif = {"$regex": q.strip(), "$options": "i"}
        filtre = {
            "$or": [
                {"nom_complet": motif},
                {"code_carte": motif},
                {"email": motif},
                {"telephone": motif},
            ]
        }
    docs = abonnes_col.find(filtre).sort("_id", -1)
    return [serialize_abonne(d) for d in docs]


@app.post("/abonnes", status_code=201)
def creer_abonne(abonne: AbonneCreate):
    maintenant = datetime.now(timezone.utc)
    expiration = maintenant + timedelta(days=30 * abonne.duree_mois)
    doc = {
        "code_carte": generer_code_carte(),
        "nom_complet": abonne.nom_complet.strip(),
        "email": abonne.email.strip(),
        "telephone": abonne.telephone.strip(),
        "type_abonnement": abonne.type_abonnement.strip(),
        "date_inscription": maintenant.isoformat(),
        "date_expiration": expiration.isoformat(),
        "emprunts_en_cours": 0,
        "total_emprunts": 0,
    }
    res = abonnes_col.insert_one(doc)
    created = abonnes_col.find_one({"_id": res.inserted_id})
    return serialize_abonne(created)


@app.post("/abonnes/{abonne_id}/renouveler")
def renouveler_abonne(abonne_id: str):
    oid = parse_object_id(abonne_id)
    abonne = abonnes_col.find_one({"_id": oid})
    if not abonne:
        raise HTTPException(status_code=404, detail="Abonné introuvable")

    base = datetime.now(timezone.utc)
    if est_abonne_actif(abonne) and abonne.get("date_expiration"):
        try:
            exp_actuelle = datetime.fromisoformat(abonne["date_expiration"])
            if exp_actuelle.tzinfo is None:
                exp_actuelle = exp_actuelle.replace(tzinfo=timezone.utc)
            base = exp_actuelle
        except ValueError:
            pass

    nouvelle_exp = base + timedelta(days=365)
    abonnes_col.update_one({"_id": oid}, {"$set": {"date_expiration": nouvelle_exp.isoformat()}})
    updated = abonnes_col.find_one({"_id": oid})
    return serialize_abonne(updated)


@app.delete("/abonnes/{abonne_id}")
def supprimer_abonne(abonne_id: str):
    oid = parse_object_id(abonne_id)
    res = abonnes_col.delete_one({"_id": oid})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Abonné introuvable")
    return {"message": "Abonné supprimé", "id": abonne_id}


@app.get("/livres")
def lister_livres(
    q: Optional[str] = None,
    categorie: Optional[str] = None,
    disponible: Optional[bool] = None,
):
    conditions = []

    if q and q.strip():
        motif = {"$regex": q.strip(), "$options": "i"}
        conditions.append({
            "$or": [
                {"titre": motif},
                {"auteur": motif},
                {"categorie": motif},
            ]
        })

    if categorie and categorie.strip():
        conditions.append({"categorie": {"$regex": f"^{categorie.strip()}$", "$options": "i"}})

    if disponible is not None:
        conditions.append({"disponible": disponible})

    filtre = {"$and": conditions} if conditions else {}
    docs = livres_col.find(filtre)
    return [serialize_livre(d) for d in docs]


@app.post("/livres", status_code=201)
def ajouter_livre(livre: LivreCreate):
    data = livre.model_dump()
    data["disponible"] = data["exemplaires"] > 0
    result = livres_col.insert_one(data)
    created = livres_col.find_one({"_id": result.inserted_id})
    return serialize_livre(created)


@app.patch("/livres/{livre_id}")
def modifier_livre(livre_id: str, maj: LivreUpdate):
    oid = parse_object_id(livre_id)
    donnees = {k: v for k, v in maj.model_dump().items() if v is not None}
    if not donnees:
        raise HTTPException(status_code=400, detail="Aucune donnée à mettre à jour")

    if "exemplaires" in donnees and "disponible" not in donnees:
        donnees["disponible"] = donnees["exemplaires"] > 0

    res = livres_col.update_one({"_id": oid}, {"$set": donnees})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Livre introuvable")

    updated = livres_col.find_one({"_id": oid})
    return serialize_livre(updated)


@app.post("/livres/{livre_id}/emprunter")
def emprunter_livre(livre_id: str, req: EmpruntRequest):
    oid = parse_object_id(livre_id)
    livre = livres_col.find_one({"_id": oid})
    if not livre:
        raise HTTPException(status_code=404, detail="Livre introuvable")

    ex_actuels = livre.get("exemplaires", 0)
    if ex_actuels <= 0:
        raise HTTPException(status_code=400, detail="Aucun exemplaire disponible")

    nom_lecteur = req.emprunteur.strip()
    code_carte = None

    if req.abonne_id:
        ab_oid = parse_object_id(req.abonne_id)
        abonne = abonnes_col.find_one({"_id": ab_oid})
        if not abonne:
            raise HTTPException(status_code=404, detail="Abonné introuvable")
        if not est_abonne_actif(abonne):
            raise HTTPException(status_code=400, detail="Abonnement expiré : veuillez renouveler la carte")
        nom_lecteur = abonne.get("nom_complet", nom_lecteur)
        code_carte = abonne.get("code_carte")
        abonnes_col.update_one(
            {"_id": ab_oid},
            {"$inc": {"emprunts_en_cours": 1, "total_emprunts": 1}},
        )

    nouveaux_ex = ex_actuels - 1
    livres_col.update_one(
        {"_id": oid},
        {"$set": {"exemplaires": nouveaux_ex, "disponible": nouveaux_ex > 0}},
    )

    emprunts_col.insert_one({
        "livre_id": str(oid),
        "abonne_id": req.abonne_id,
        "code_carte": code_carte,
        "titre": livre.get("titre"),
        "emprunteur": nom_lecteur,
        "action": "EMPRUNT",
        "date": datetime.now(timezone.utc).isoformat(),
    })

    updated = livres_col.find_one({"_id": oid})
    return serialize_livre(updated)


@app.post("/livres/{livre_id}/retourner")
def retourner_livre(livre_id: str, req: EmpruntRequest):
    oid = parse_object_id(livre_id)
    livre = livres_col.find_one({"_id": oid})
    if not livre:
        raise HTTPException(status_code=404, detail="Livre introuvable")

    nom_lecteur = req.emprunteur.strip()
    code_carte = None

    if req.abonne_id:
        ab_oid = parse_object_id(req.abonne_id)
        abonne = abonnes_col.find_one({"_id": ab_oid})
        if abonne:
            nom_lecteur = abonne.get("nom_complet", nom_lecteur)
            code_carte = abonne.get("code_carte")
            if abonne.get("emprunts_en_cours", 0) > 0:
                abonnes_col.update_one({"_id": ab_oid}, {"$inc": {"emprunts_en_cours": -1}})

    nouveaux_ex = livre.get("exemplaires", 0) + 1
    livres_col.update_one(
        {"_id": oid},
        {"$set": {"exemplaires": nouveaux_ex, "disponible": True}},
    )

    emprunts_col.insert_one({
        "livre_id": str(oid),
        "abonne_id": req.abonne_id,
        "code_carte": code_carte,
        "titre": livre.get("titre"),
        "emprunteur": nom_lecteur,
        "action": "RETOUR",
        "date": datetime.now(timezone.utc).isoformat(),
    })

    updated = livres_col.find_one({"_id": oid})
    return serialize_livre(updated)


@app.get("/emprunts")
def lister_emprunts():
    docs = emprunts_col.find().sort("_id", -1).limit(30)
    return [serialize_emprunt(d) for d in docs]


@app.delete("/livres/{livre_id}")
def supprimer_livre(livre_id: str):
    oid = parse_object_id(livre_id)
    res = livres_col.delete_one({"_id": oid})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Livre introuvable")
    return {"message": "Livre supprimé", "id": livre_id}
