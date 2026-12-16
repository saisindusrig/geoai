"""Stable errors for HTTP, jobs and Assistant tools."""

from typing import Any


class UnifiedRoutingError(Exception):
    error_code = "UNIFIED_ROUTING_ERROR"
    http_status = 422
    recoverable = True

    def __init__(self, message: str, *, details: dict[str, Any] | None = None,
                 suggested_actions: list[str] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}
        self.suggested_actions = suggested_actions or []

    def as_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code, "message": self.message,
            "http_status": self.http_status, "details": self.details,
            "recoverable": self.recoverable, "suggested_actions": self.suggested_actions,
        }


class AmbiguousStructureIntentError(UnifiedRoutingError):
    error_code = "AMBIGUOUS_STRUCTURE_INTENT"


class UnsupportedStructureTypeError(UnifiedRoutingError):
    error_code = "UNSUPPORTED_STRUCTURE_TYPE"


class DimensionOutOfEnvelopeError(UnifiedRoutingError):
    error_code = "DIMENSION_OUT_OF_ENVELOPE"


class MissingGeometryOrCrsError(UnifiedRoutingError):
    error_code = "MISSING_GEOMETRY_OR_CRS"


class InvalidDesignBasisError(UnifiedRoutingError):
    error_code = "INVALID_DESIGN_BASIS"


class UnsupportedCadProfileError(UnifiedRoutingError):
    error_code = "UNSUPPORTED_CAD_PROFILE"


class FinalizationConflictError(UnifiedRoutingError):
    error_code = "FINALIZATION_CONFLICT"
    http_status = 409


class EngineeringInputUnavailableError(UnifiedRoutingError):
    error_code = "ENGINEERING_INPUT_UNAVAILABLE"


class GeneratorExecutionError(UnifiedRoutingError):
    error_code = "GENERATOR_EXECUTION_ERROR"
    http_status = 500
    recoverable = False


class ArtifactPublicationError(UnifiedRoutingError):
    error_code = "ARTIFACT_PUBLICATION_UNAVAILABLE"
    http_status = 503
