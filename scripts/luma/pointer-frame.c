#include <stdio.h>
#include <string.h>
#include <wayland-client.h>

static const struct wl_interface *motion_args[3];
static const struct wl_message motion = {"motion", "uff", motion_args};
static const struct wl_interface pointer = {"zwlr_virtual_pointer_v1", 1, 1, &motion, 0, NULL};
static const struct wl_interface *create_args[] = {&wl_seat_interface, &pointer};
static const struct wl_message create = {"create_virtual_pointer", "?on", create_args};
static const struct wl_interface manager = {"zwlr_virtual_pointer_manager_v1", 1, 1, &create, 0, NULL};
static struct wl_proxy *device;
static void global(void *data, struct wl_registry *registry, uint32_t name, const char *interface, uint32_t version) {
    (void)data; (void)version;
    if (strcmp(interface,manager.name)) return;
    struct wl_proxy *factory = wl_registry_bind(registry, name, &manager, 1);
    device = wl_proxy_marshal_flags(factory, 0, &pointer, 1, 0, NULL, NULL);
}
static void removed(void *data, struct wl_registry *registry, uint32_t name) { (void)data; (void)registry; (void)name; }
static const struct wl_registry_listener listener = {global,removed};
int main(int argc, char **argv) {
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) return 1;
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &listener, NULL);
    if (wl_display_roundtrip(display)<0 || !device) return 1;
    if (argc == 2 && !strcmp(argv[1], "--wait")) {
        if (wl_display_roundtrip(display)<0 || putchar('+') == EOF || fflush(stdout) || getchar() != '+') return 1;
    }
    wl_proxy_marshal_flags(device, 0, NULL, 1, 0, 0u, 0, 0);
    if (wl_display_roundtrip(display)<0) return 1;
    wl_display_disconnect(display);
    return 0;
}
