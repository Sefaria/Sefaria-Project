#
# def no_docstring():
#     return 0
#
# def bad_docstring(a, b, c=None):
#     """
#     Blah blah
#     :param a:
#     :param b:
#     :return:
#     """
#     return None


def missing_desc_docstring(a: int, b, c=None) -> int:
    a += 1
    return a


# TODO this is a hanging todo which should be resolved
