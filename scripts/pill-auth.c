#define GCR_API_SUBJECT_TO_CHANGE
#include <gcr/gcr-base.h>
#include <glib-unix.h>
#include <json-glib/json-glib.h>
#include <systemd/sd-bus.h>
#include <stdio.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <unistd.h>

#define KEYRING_SERVICE "org.gnome.keyring.SystemPrompter"
#define SUDO_SERVICE "org.modesty.SudoPrompt"

static const char *properties[] = {
    NULL, "title", "message", "description", "warning", "continue-label", "cancel-label",
    "choice-label", "choice-chosen", "password-new", "password-strength", "caller-window"
};

typedef struct {
    GObject parent;
    GValue values[G_N_ELEMENTS(properties)];
    GTask *task;
    char *password;
    gboolean confirm, admin;
    guint timeout;
} Pill;
typedef GObjectClass PillClass;
static void prompt_interface(GcrPromptIface *iface);
G_DEFINE_TYPE_WITH_CODE(Pill, pill, G_TYPE_OBJECT, G_IMPLEMENT_INTERFACE(GCR_TYPE_PROMPT, prompt_interface))

static Pill *active;
static guint serial;
static GMainLoop *loop;
static gboolean stopping;

static void get_property(GObject *obj, guint id, GValue *value, GParamSpec *spec) {
    if (g_str_equal(spec->name, "password-strength")) {
        // GCR treats zero as an empty password and offers unencrypted storage.
        const char *password = ((Pill *)obj)->password;
        g_value_set_int(value, password && *password ? 1 : 0);
        return;
    }
    g_value_copy(&((Pill *)obj)->values[id], value);
}

static void set_property(GObject *obj, guint id, const GValue *value, GParamSpec *spec) {
    g_value_copy(value, &((Pill *)obj)->values[id]);
}

static void finalize(GObject *obj) {
    Pill *p = (Pill *)obj;
    for (guint i = 1; i < G_N_ELEMENTS(properties); i++)
        g_value_unset(&p->values[i]);
    g_clear_pointer(&p->password, gcr_secure_memory_strfree);
    G_OBJECT_CLASS(pill_parent_class)->finalize(obj);
}

static void pill_class_init(PillClass *klass) {
    klass->get_property = get_property;
    klass->set_property = set_property;
    klass->finalize = finalize;
    for (guint i = 1; i < G_N_ELEMENTS(properties); i++)
        g_object_class_override_property(klass, i, properties[i]);
}

static void pill_init(Pill *p) {
    for (guint i = 1; i < G_N_ELEMENTS(properties); i++) {
        GParamSpec *spec = g_object_class_find_property(G_OBJECT_GET_CLASS(p), properties[i]);
        g_value_init(&p->values[i], spec->value_type);
        g_param_value_set_default(spec, &p->values[i]);
    }
}

static void complete(Pill *p, gboolean accepted, gboolean choice, const char *password) {
    if (!p->task) return;
    GTask *task = g_steal_pointer(&p->task);
    active = NULL;
    g_clear_handle_id(&p->timeout, g_source_remove);
    if (accepted) {
        gcr_prompt_set_choice_chosen(GCR_PROMPT(p), choice);
        if (!p->confirm) {
            p->password = gcr_secure_memory_strdup(password);
            g_object_notify(G_OBJECT(p), "password-strength");
        }
    }
    if (!stopping) printf("{\"event\":\"done\",\"id\":%u}\n", serial);
    g_task_return_boolean(task, accepted);
    g_object_unref(task);
}

static void close_prompt(GcrPrompt *prompt) {
    complete((Pill *)prompt, FALSE, FALSE, NULL);
}

static gboolean expire(gpointer data) {
    ((Pill *)data)->timeout = 0;
    close_prompt(data);
    return G_SOURCE_REMOVE;
}

static void start(GcrPrompt *prompt, GCancellable *cancel, GAsyncReadyCallback cb,
                  gpointer data, gboolean confirm) {
    Pill *p = (Pill *)prompt;
    GTask *task = g_task_new(p, cancel, cb, data);
    if (stopping || active || g_cancellable_is_cancelled(cancel)) {
        g_task_return_boolean(task, FALSE);
        g_object_unref(task);
        return;
    }
    active = p;
    p->task = task;
    p->confirm = confirm;
    g_clear_pointer(&p->password, gcr_secure_memory_strfree);
    p->timeout = g_timeout_add_seconds(90, expire, p);
    g_autoptr(JsonNode) node = json_node_new(JSON_NODE_OBJECT);
    JsonObject *event = json_object_new();
    json_node_take_object(node, event);
    json_object_set_string_member(event, "event", "request");
    json_object_set_int_member(event, "id", ++serial);
    json_object_set_boolean_member(event, "confirm", confirm);
    json_object_set_boolean_member(event, "admin", p->admin);
    for (guint i = 1; i < G_N_ELEMENTS(properties); i++) {
        GValue *v = &p->values[i];
        if (g_str_equal(properties[i], "caller-window")) continue;
        if (G_VALUE_HOLDS_STRING(v) && g_value_get_string(v))
            json_object_set_string_member(event, properties[i], g_value_get_string(v));
        if (G_VALUE_HOLDS_BOOLEAN(v))
            json_object_set_boolean_member(event, properties[i], g_value_get_boolean(v));
    }
    g_autofree char *line = json_to_string(node, FALSE);
    puts(line);
}

static void password_async(GcrPrompt *p, GCancellable *c, GAsyncReadyCallback cb, gpointer data) {
    start(p, c, cb, data, FALSE);
}

static void confirm_async(GcrPrompt *p, GCancellable *c, GAsyncReadyCallback cb, gpointer data) {
    start(p, c, cb, data, TRUE);
}

static const char *password_finish(GcrPrompt *p, GAsyncResult *r, GError **error) {
    return g_task_propagate_boolean(G_TASK(r), error) ? ((Pill *)p)->password : NULL;
}

static GcrPromptReply confirm_finish(GcrPrompt *p, GAsyncResult *r, GError **error) {
    return g_task_propagate_boolean(G_TASK(r), error) ? GCR_PROMPT_REPLY_CONTINUE : GCR_PROMPT_REPLY_CANCEL;
}

static void prompt_interface(GcrPromptIface *iface) {
    iface->prompt_password_async = password_async;
    iface->prompt_password_finish = password_finish;
    iface->prompt_confirm_async = confirm_async;
    iface->prompt_confirm_finish = confirm_finish;
    iface->prompt_close = close_prompt;
}

// Only the shell's child pipe carries responses. Never reuse a reply after cancellation.
#define LINE_CAPACITY 16384
static gboolean read_input(gint fd, GIOCondition condition, gpointer data) {
    static size_t used;
    char *line = data;
    ssize_t n = read(fd, line + used, LINE_CAPACITY - used);
    if (n <= 0) {
        g_main_loop_quit(loop);
        return G_SOURCE_REMOVE;
    }
    used += n;
    char *end;
    while ((end = memchr(line, '\n', used))) {
        *end = 0;
        char *rest;
        guint64 id = g_ascii_strtoull(line, &rest, 10);
        if (active && id == serial && end - rest >= 3 && rest[0] == ':') {
            const char *value = rest + 3;
            gboolean ok = rest[1] == '1' && (active->confirm || *value);
            complete(active, ok, rest[2] == '1', value);
        }
        size_t len = end + 1 - line;
        used -= len;
        memmove(line, end + 1, used);
        explicit_bzero(line + used, len);
    }
    if (used == LINE_CAPACITY) {
        g_main_loop_quit(loop);
        return G_SOURCE_REMOVE;
    }
    return G_SOURCE_CONTINUE;
}

static gboolean same_executable(pid_t pid, const char *path) {
    struct stat actual, expected;
    char exe[64];
    snprintf(exe, sizeof exe, "/proc/%d/exe", pid);
    return stat(exe, &actual) == 0 && stat(path, &expected) == 0 &&
           actual.st_dev == expected.st_dev && actual.st_ino == expected.st_ino;
}

static char *verified_peer(const char *name, const char *executable) {
    sd_bus *bus = NULL;
    sd_bus_creds *creds = NULL;
    const char *unique;
    pid_t pid;
    char *result = NULL;
    if (name && sd_bus_open_user(&bus) >= 0 &&
        sd_bus_get_name_creds(bus, name, SD_BUS_CREDS_PID | SD_BUS_CREDS_UNIQUE_NAME, &creds) >= 0 &&
        sd_bus_creds_get_pid(creds, &pid) >= 0 && same_executable(pid, executable) &&
        sd_bus_creds_get_unique_name(creds, &unique) >= 0)
        result = g_strdup(unique);
    sd_bus_creds_unref(creds);
    sd_bus_unref(bus);
    return result;
}

static GDBusMessage *verify_sender(GDBusConnection *bus, GDBusMessage *msg, gboolean incoming, gpointer data) {
    if (!incoming || g_dbus_message_get_message_type(msg) != G_DBUS_MESSAGE_TYPE_METHOD_CALL)
        return msg;
    g_autofree char *peer = verified_peer(g_dbus_message_get_sender(msg), data);
    if (peer) return msg;
    g_autoptr(GDBusMessage) error = g_dbus_message_new_method_error_literal(msg,
        "org.freedesktop.DBus.Error.AccessDenied", "Unverified prompt source");
    g_dbus_connection_send_message(bus, error, G_DBUS_SEND_MESSAGE_FLAGS_NONE, NULL, NULL);
    g_object_unref(msg);
    return NULL;
}

static void acquired(GDBusConnection *bus, const char *name, gpointer data) {
    puts("{\"event\":\"ready\"}");
}

static void lost(GDBusConnection *bus, const char *name, gpointer data) {
    puts("{\"event\":\"standby\"}");
    if (active) close_prompt(GCR_PROMPT(active));
}

static gboolean stop_waiting(gpointer data) {
    g_main_loop_quit(loop);
    return G_SOURCE_REMOVE;
}

static void prompt_closed(GcrSystemPrompter *service, GParamSpec *spec, gpointer data) {
    if (!gcr_system_prompter_get_prompting(service)) g_main_loop_quit(loop);
}

static GcrPrompt *admin_prompt(GcrSystemPrompter *service, gpointer data) {
    Pill *p = g_object_new(pill_get_type(), NULL);
    p->admin = TRUE;
    return GCR_PROMPT(p);
}

// sudo -A starts the helper as the invoking user. Only answer its private pipe.
static gboolean sudo_parent(void) {
    struct stat output;
    if (fstat(STDOUT_FILENO, &output) || !S_ISFIFO(output.st_mode)) return FALSE;
    g_autofree char *path = g_strdup_printf("/proc/%d/status", getppid());
    g_autofree char *status = NULL;
    if (!g_file_get_contents(path, &status, NULL, NULL)) return FALSE;
    const char *ids = strstr(status, "\nUid:");
    unsigned real, effective;
    return g_str_has_prefix(status, "Name:\tsudo\n") && ids &&
           sscanf(ids, "\nUid: %u %u", &real, &effective) == 2 && effective == 0;
}

static int askpass(void) {
    pid_t parent = getppid();
    if (!sudo_parent()) return 1;
    g_autofree char *owner = verified_peer(SUDO_SERVICE, "/proc/self/exe");
    if (!owner) return 1;
    GcrPrompt *prompt = gcr_system_prompt_open_for_prompter(owner, 5, NULL, NULL);
    if (!prompt) return 1;
    gcr_prompt_set_message(prompt, "Approve the sudo command in your terminal.");
    gcr_prompt_set_continue_label(prompt, "Authorize");
    const char *reply = gcr_prompt_password_run(prompt, NULL, NULL);
    gboolean sent = reply && *reply && getppid() == parent && sudo_parent() && puts(reply) >= 0;
    gcr_system_prompt_close(GCR_SYSTEM_PROMPT(prompt), NULL, NULL);
    g_object_unref(prompt);
    return sent ? 0 : 1;
}

int main(int argc, char **argv) {
    g_unsetenv("G_MESSAGES_DEBUG");
    g_unsetenv("G_DBUS_DEBUG");
    setrlimit(RLIMIT_CORE, &(struct rlimit){0, 0});
    setvbuf(stdout, NULL, _IOLBF, 0);
    struct stat input;
    if (argc != 2) return 1;
    if (!g_str_equal(argv[1], "--agent") || sudo_parent()) return askpass();
    if (fstat(0, &input) || !S_ISFIFO(input.st_mode))
        return 1;
    g_autoptr(GDBusConnection) bus = g_bus_get_sync(G_BUS_TYPE_SESSION, NULL, NULL);
    if (!bus) return 1;
    g_dbus_connection_add_filter(bus, verify_sender, "/usr/bin/gnome-keyring-daemon", NULL);
    g_autoptr(GcrSystemPrompter) service = gcr_system_prompter_new(GCR_SYSTEM_PROMPTER_SINGLE, pill_get_type());
    gcr_system_prompter_register(service, bus);
    guint owner = g_bus_own_name_on_connection(bus, KEYRING_SERVICE, G_BUS_NAME_OWNER_FLAGS_NONE, acquired, lost, NULL, NULL);
    // Separate connections keep the verified source bound to each GCR prompt.
    g_autofree char *address = g_dbus_address_get_for_bus_sync(G_BUS_TYPE_SESSION, NULL, NULL);
    g_autoptr(GDBusConnection) admin = g_dbus_connection_new_for_address_sync(address,
        G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT | G_DBUS_CONNECTION_FLAGS_MESSAGE_BUS_CONNECTION, NULL, NULL, NULL);
    g_autoptr(GcrSystemPrompter) sudo_service = gcr_system_prompter_new(GCR_SYSTEM_PROMPTER_SINGLE, pill_get_type());
    guint sudo_owner = 0;
    if (admin) {
        g_dbus_connection_add_filter(admin, verify_sender, "/proc/self/exe", NULL);
        g_signal_connect(sudo_service, "new-prompt", G_CALLBACK(admin_prompt), NULL);
        gcr_system_prompter_register(sudo_service, admin);
        sudo_owner = g_bus_own_name_on_connection(admin, SUDO_SERVICE, G_BUS_NAME_OWNER_FLAGS_NONE, NULL, NULL, NULL, NULL);
    }
    loop = g_main_loop_new(NULL, FALSE);
    char *line = gcr_secure_memory_alloc(LINE_CAPACITY);
    g_unix_fd_add(STDIN_FILENO, G_IO_IN | G_IO_HUP | G_IO_ERR, read_input, line);
    g_main_loop_run(loop);
    gcr_secure_memory_free(line);
    // Let the requester receive Cancel before the prompter disappears from D-Bus.
    stopping = TRUE;
    if (active) {
        GcrSystemPrompter *pending = active->admin ? sudo_service : service;
        g_signal_connect(pending, "notify::prompting", G_CALLBACK(prompt_closed), NULL);
        close_prompt(GCR_PROMPT(active));
        g_timeout_add(1500, stop_waiting, NULL);
        g_main_loop_run(loop);
    }
    gcr_system_prompter_unregister(service, FALSE);
    g_bus_unown_name(owner);
    if (sudo_owner) {
        gcr_system_prompter_unregister(sudo_service, FALSE);
        g_bus_unown_name(sudo_owner);
    }
    g_main_loop_unref(loop);
    return 0;
}
