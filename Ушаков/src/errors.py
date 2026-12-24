class ProjectError(Exception):
    """Базовое исключение проекта."""


class DataError(ProjectError):
    """Некорректные или вырожденные входные/геометрические данные."""


class BuildError(ProjectError):
    """Ошибка подключения к КОМПАС-3D, построения модели или сохранения."""