"""Erreurs que les services IA et audio peuvent lever."""


class ServiceUnavailableError(Exception):
    """Fournisseur indisponible (clé refusée, erreur 503, délai dépassé...)."""


class AIUnavailableError(ServiceUnavailableError):
    """Message préparé par le module IA, sans réponse brute du fournisseur."""


class RateLimitedError(Exception):
    """Quota dépassé (erreur 429)."""


class InvalidServiceResponseError(Exception):
    """Réponse du fournisseur inutilisable (JSON cassé...)."""
