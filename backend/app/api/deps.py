from typing import Annotated

from fastapi import Depends, Request

from app.core.container import Services


def _services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(_services)]
