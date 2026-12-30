import tomllib
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, model_validator

from pm_copilot.libraries.models import (
    DIRECTORY_PATTERN,
    SLUG_PATTERN,
    Library,
    LibraryKind,
    Organization,
)

BUNDLED_LIBRARIES_FILE = "libraries.toml"


class LibrariesFileError(Exception):
    pass


class LibraryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization: Organization
    name: str = Field(pattern=SLUG_PATTERN, max_length=100)
    kind: LibraryKind
    repository: str | None = Field(default=None, pattern=SLUG_PATTERN, max_length=100)
    directory: str = Field(default="", pattern=DIRECTORY_PATTERN, max_length=200)
    documents: tuple[str, ...] = Field(default=(), max_length=20)

    def to_library(self) -> Library:
        repository = self.repository or self.name
        url = f"https://github.com/{self.organization}/{repository}"
        return Library(
            organization=self.organization,
            name=self.name,
            kind=self.kind,
            repository_url=HttpUrl(f"{url}/tree/HEAD/{self.directory}" if self.directory else url),
            github_repository=repository,
            directory=self.directory,
            documents=self.documents,
        )


class LibrariesFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    libraries: list[LibraryEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def names_are_unique(self) -> LibrariesFile:
        seen: set[tuple[str, str]] = set()
        for entry in self.libraries:
            key = (entry.organization, entry.name)
            if key in seen:
                raise ValueError(f"library '{entry.organization}/{entry.name}' is listed twice")
            seen.add(key)
        return self


def load_libraries(path: Path | None = None) -> tuple[Library, ...]:
    source = str(path) if path else f"the bundled {BUNDLED_LIBRARIES_FILE}"
    try:
        text = (
            path.read_text() if path else (files(__package__) / BUNDLED_LIBRARIES_FILE).read_text()
        )
        config = LibrariesFile.model_validate(tomllib.loads(text))
    except OSError as error:
        raise LibrariesFileError(f"Cannot read the libraries file {source}: {error}") from error
    except tomllib.TOMLDecodeError as error:
        raise LibrariesFileError(
            f"The libraries file {source} is not valid TOML: {error}"
        ) from error
    except ValidationError as error:
        raise LibrariesFileError(f"The libraries file {source} is invalid: {error}") from error
    return tuple(entry.to_library() for entry in config.libraries)
