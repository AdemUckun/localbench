from .base import CommandResult, IsolationLevel, OutputChunk, Sandbox
from .docker_sandbox import DockerSandbox, DockerUnavailableError
from .local_sandbox import LocalProcessSandbox

__all__ = [
    "CommandResult",
    "IsolationLevel",
    "OutputChunk",
    "Sandbox",
    "DockerSandbox",
    "DockerUnavailableError",
    "LocalProcessSandbox",
    "create_sandbox",
]


async def create_sandbox(prefer_docker: bool = True, **kwargs) -> Sandbox:
    """Pick the best available sandbox backend.

    Returns a DockerSandbox if Docker is usable and not disabled; otherwise
    falls back to LocalProcessSandbox. Callers MUST check `.isolation_level`
    on the result and inform the user which one they got — this function
    does not hide the distinction.
    """
    if prefer_docker and await DockerSandbox.check_available():
        return DockerSandbox(**kwargs)
    return LocalProcessSandbox()
