"""
Builds the upload modules listed in modules.yaml when the app starts.
"""
import importlib

from flask import current_app

from app.core.module import UploadModule
from app.core.routes import module_blueprint


def handler_class(handler):
    """A module's class, from 'package.module:Class' (or the class itself, as the tests pass it)."""
    if isinstance(handler, str):
        module_path, _, class_name = handler.partition(':')
        handler = getattr(importlib.import_module(module_path), class_name)
    if not (isinstance(handler, type) and issubclass(handler, UploadModule)):
        raise TypeError(f'{handler!r} is not an UploadModule subclass.')
    return handler


def install_modules(app):
    """Check every module's settings and register its routes. A bad module stops the app."""
    modules = {}
    for key, settings in app.config['UPLOAD_MODULES'].items():
        module = handler_class(settings['handler'])(key)
        module.check_settings(settings)
        app.register_blueprint(module_blueprint(module, settings))
        modules[key] = module
    app.extensions['upload_modules'] = modules


def installed_modules():
    return list(current_app.extensions['upload_modules'].values())


def get_module(key):
    return current_app.extensions['upload_modules'][key]


def modules_for(user):
    """The modules this user has a role in, in modules.yaml order."""
    return [module for module in installed_modules() if user.can_use_module(module.key)]
