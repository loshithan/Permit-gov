"""Data contracts. Legal metadata comes from the manifest, never from guessing."""
from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class Category(str, Enum):
    """Supported BuildConnect regulatory categories."""

    OWNERSHIP = "land_ownership_submission"
    ZONING = "zoning_site_access"
    CLASSIFICATION = "building_categorization_clearance"
    DENSITY = "density_far_coverage_setbacks"
    SLOPE = "slope_geotechnical"
    STRUCTURE = "architecture_structure"
    UTILITIES = "utilities_sanitation_environment"
    FIRE_TRAFFIC = "fire_traffic_external"


class Status(str, Enum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    SUPERSEDED = "superseded"


class CategoryRule(BaseModel):
    first: int
    last: int
    categories: list[Category]

    @model_validator(mode="after")
    def valid_range(self) -> CategoryRule:
        if self.first < 1 or self.last < self.first:
            raise ValueError("category rule must have a positive, ascending section range")
        return self


class DocumentManifest(BaseModel):
    document_id: str
    file: str
    document_title: str
    authority: str
    jurisdiction: str
    effective_date: date | None = None
    version: str
    source_url: str
    verification_status: Status = Status.UNVERIFIED
    verified_by: str | None = None
    verified_on: date | None = None
    category_rules: list[CategoryRule] = Field(default_factory=list)
    review_pages: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def verified_needs_evidence(self) -> DocumentManifest:
        if self.verification_status == Status.VERIFIED and not (
                self.verified_by and self.verified_on):
            raise ValueError("verified documents need verified_by and verified_on")
        return self


class Chunk(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    authority: str
    jurisdiction: str
    categories: list[Category] = Field(default_factory=list)
    section_number: str | None = None
    section_title: str | None = None
    page_number: int
    page_end: int
    effective_date: date | None = None
    version: str
    source_url: str
    verification_status: Status
    needs_review: bool = False
    text: str

    @model_validator(mode="after")
    def valid_pages(self) -> Chunk:
        if self.page_number < 1 or self.page_end < self.page_number:
            raise ValueError("chunk page range must be positive and ascending")
        if not self.text.strip():
            raise ValueError("chunk text must not be empty")
        return self
