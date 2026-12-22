#pragma once
// Built-in upload credential, used when the device Keychain holds no secret. An empty
// string disables it. The real value lives in the git-ignored BXUploadSecret.local.h.
#if __has_include("BXUploadSecret.local.h")
#import "BXUploadSecret.local.h"
#else
#define BX_BUILTIN_UPLOAD_SECRET @""
#endif
