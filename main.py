from datetime import datetime
from typing import List

from fastapi import FastAPI, Depends, HTTPException, Query
from pydantic import BaseModel, validator
from sqlalchemy import Column, DateTime, Integer, String, create_engine, desc, asc
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import Session, sessionmaker
from fuzzywuzzy import fuzz
from starlette.responses import JSONResponse

app = FastAPI()

DATABASE_URL = "sqlite:///./animals.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class AnimalDB(Base):
    __tablename__ = "animals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(30, collation="NOCASE"), nullable=False, index=True, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(bind=engine)

class AnimalCreate(BaseModel):
    name: str

    @validator("name")
    def validate_name(cls, nameValue: str) -> str:
        if not nameValue:
            raise ValueError({
            "error": "InvalidNameFormat",
            "message": "Nazwa zwierzęcia musi mieć nie mniej niż 2 litery"
        })
        if nameValue.endswith(" "):
            raise ValueError({
            "error": "InvalidNameFormat",
            "message": "Nazwa zwierzęcia nie może miec na końcu spacji"
        })
        nameValueStripped = nameValue.strip()
        if len(nameValueStripped) < 2 or len(nameValueStripped) > 30:
            raise ValueError({
            "error": "InvalidNameFormat",
            "message": "Nazwa zwierzęcia musi mieć nie mniej niż 2 litery oraz nie więcej niż 30 liter"
        })
        for ch in nameValueStripped:
            if not (ch.isalpha() or ch == "-"):
                raise ValueError({
            "error": "InvalidNameFormat",
            "message": "Nazwa może zawierać jedynie litery i myślniki"
        })
        return nameValueStripped


class AnimalOut(BaseModel):
    id: int
    name: str
    created_at: datetime


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.post("/animals", response_model=AnimalOut)
def create_animal(animal: AnimalCreate, db: Session = Depends(get_db)):
    new_animal = AnimalDB(name=animal.name)
    db.add(new_animal)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return JSONResponse(
            status_code=400,
            content={"error": "DuplicateName", "message": "Nazwa już istnieje"}
        )
    db.refresh(new_animal)
    return new_animal

@app.get("/animals", response_model=List[AnimalOut])
def get_animals(
    sort: str = Query(None),
    from_date: str = Query(None, alias="from"),
    to_date: str = Query(None, alias="to"),
    db: Session = Depends(get_db)
):
    query = db.query(AnimalDB)

    if from_date:
        try:
            from_dt = datetime.strptime(from_date, "%Y-%m-%d")
            query = query.filter(AnimalDB.created_at >= from_dt)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Niepoprawny format from_date: {from_date}")
    if to_date:
        try:
            to_dt = datetime.strptime(to_date, "%Y-%m-%d")
            query = query.filter(AnimalDB.created_at <= to_dt)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Niepoprawny format to_date: {to_date}")

    if sort:
        if sort == "name":
            query = query.order_by(AnimalDB.name.asc())
        elif sort == "-name":
            query = query.order_by(AnimalDB.name.desc())
        else:
            return JSONResponse(
                status_code=400,
                content={"error": "InvalidSortParameter", "message": "Zły parametr sortowania"}
            )

    animals = query.all()

    return animals

@app.get("/animals/{animal_id}", response_model=AnimalOut)
def get_animal(animal_id: int, db: Session = Depends(get_db)):
    animal = db.query(AnimalDB).get(animal_id)
    if not animal:
        return JSONResponse(
            status_code=404,
            content={"error": "AnimalNotFound", "message": f"Nie znaleziono zwierzęcia o id {animal_id}"}
        )
    return animal


# NIE DZIAŁA I MAM DOŚĆ :D
@app.get("/animals/search", response_model=List[AnimalOut])
def search_animals_fuzzy(
        name: str = Query(None, min_length=0, description="Fragment nazwy do wyszukania"),
        db: Session = Depends(get_db)
):
    search_pattern = f"%{name}%"
    potential_animals = db.query(AnimalDB).filter(
        AnimalDB.name.ilike(search_pattern)
    ).all()

    results = [
        a for a in potential_animals
        if fuzz.partial_ratio(a.name.lower(), name.lower()) >= 70
    ]

    if not results:
        return JSONResponse(
            status_code=404,
            content={"error": "SearchNotFound", "message": f"Nie znaleziono zwierzęcia pasującego do '{name}'"}
        )
    return results


@app.put("/animals/{animal_id}", response_model=AnimalOut)
def update_animal(animal_id: int, animal: AnimalCreate, db: Session = Depends(get_db)):
    db_animal = db.query(AnimalDB).get(animal_id)
    if not db_animal:
        return JSONResponse(
            status_code=404,
            content={"error": "AnimalNotFound", "message": f"Nie znaleziono zwierzęcia o id {animal_id}"}
        )
    db_animal.name = animal.name
    db.commit()
    db.refresh(db_animal)
    return db_animal

@app.delete("/animals/{animal_id}")
def delete_animal(animal_id: int, db: Session = Depends(get_db)):
    db_animal = db.query(AnimalDB).get(animal_id)
    if not db_animal:
        return JSONResponse(
            status_code=404,
            content={"error": "AnimalNotFound", "message": f"Nie znaleziono zwierzęcia o id {animal_id}"}
        )
    db.delete(db_animal)
    db.commit()
    return {"message": f"Zwierzę o id {animal_id} zostało usunięte"}