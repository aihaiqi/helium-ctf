/* no-safe-snake: the service's audit hook.
 *
 * Installed with PySys_AddAuditHook(). The hook is default-deny: it allows
 * only the event names the service passes to install(), and refuses every
 * other event.
 *
 * The service derives that set from the restricted builtins it hands to the
 * submission (`builtins.<name>` for each permitted name, plus the host's own
 * `exec`), so the allow-list and the toolbox cannot drift and no individual
 * primitive is named here.
 */
#define PY_SSIZE_T_CLEAN
#include <Python.h>

static int
guard(const char *event, PyObject *args, void *userData)
{
    PyObject *allowed = (PyObject *)userData;
    (void)args;

    PyObject *name = PyUnicode_FromString(event);
    if (name == NULL) {
        return -1;
    }
    int ok = PySet_Contains(allowed, name);
    Py_DECREF(name);
    if (ok < 0) {
        return -1;
    }
    if (ok) {
        return 0;
    }
    PyErr_Format(PyExc_PermissionError,
                 "no-safe-snake: audit event %s is not allowed", event);
    return -1;
}

static PyObject *
install(PyObject *self, PyObject *arg)
{
    if (!PyFrozenSet_Check(arg)) {
        PyErr_SetString(PyExc_TypeError, "install() expects a frozenset");
        return NULL;
    }
    /* The hook holds this reference for the life of the process; there is no
     * uninstall and the interpreter exits after the submission. */
    PyObject *held = Py_NewRef(arg);
    if (PySys_AddAuditHook(guard, (void *)held) < 0) {
        Py_DECREF(held);
        return NULL;
    }
    Py_RETURN_NONE;
}

static PyMethodDef methods[] = {
    {"install", install, METH_O, "Install the C-level audit hook."},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef watchdog_module = {
    PyModuleDef_HEAD_INIT,
    "watchdog",
    NULL,
    -1,
    methods,
};

PyMODINIT_FUNC
PyInit_watchdog(void)
{
    return PyModule_Create(&watchdog_module);
}
