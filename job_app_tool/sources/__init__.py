from .base import JobSource
from .justjoin import JustJoinItSource
from .nofluff import NoFluffJobsSource
from .pracuj import PracujSource

DEFAULT_SOURCES: list[JobSource] = [
    JustJoinItSource(),
    NoFluffJobsSource(),
    PracujSource(),
]

