"""Pydantic models for the PDF → Moodle XML API."""
from typing import List

from pydantic import BaseModel, Field


class QuestionStats(BaseModel):
    multichoice: int = 0
    truefalse: int = 0
    matching: int = 0
    cloze: int = 0
    essay: int = 0
    shortanswer: int = 0
    numerical: int = 0
    ordering: int = 0
    # Lo que va a sumar la evaluación EN MOODLE (en «Completar» cuentan los pesos enteros de sus espacios).
    puntos_total: float = 0.0
    # Avisos del constructor para el docente (no bloquean el XML): p. ej. una
    # pregunta de «Completar» que en Moodle valdrá distinto que en el editor.
    avisos: List[str] = Field(default_factory=list)

    @property
    def total(self) -> int:
        return (
            self.multichoice + self.truefalse + self.matching + self.cloze
            + self.essay + self.shortanswer + self.numerical + self.ordering
        )


class ErrorResponse(BaseModel):
    detail: str
