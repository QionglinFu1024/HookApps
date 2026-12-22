/* Stable API for a host that reserves @rpath/WeChatProPluginBridge.dylib
   when built from its authorized source. The SDK linker adds the chosen libraries. */
int WeChatProPluginBridgeVersion(void) {
    return 1;
}
