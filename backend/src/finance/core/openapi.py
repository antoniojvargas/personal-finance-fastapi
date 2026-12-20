"""OpenAPI utilities shared across the application."""

from typing import Any


def generate_unique_operation_id(route: Any) -> str:
    """Generate stable operation IDs from route path and method.

    Format: {tag}_{path_without_slashes}_{method_lower}
    e.g., "auth_post_api_auth_magic_link_post"

    Works with both APIRoute and _EffectiveRouteContext objects.
    """

    # Check for required attributes (tags, path, methods)
    if not (hasattr(route, "tags") and hasattr(route, "path") and hasattr(route, "methods")):
        return getattr(route, "name", "unknown")

    # Get tag from route (first tag if multiple)
    tag = route.tags[0] if route.tags else "default"

    # Normalize path: remove leading/trailing slashes, replace remaining with underscores
    path = route.path.strip("/").replace("/", "_").replace("{", "").replace("}", "")

    # Handle empty path (root)
    if not path:
        path = "root"

    # route.methods is a set, get first element
    method = next(iter(route.methods)).lower() if route.methods else "get"

    return f"{tag}_{path}_{method}"
