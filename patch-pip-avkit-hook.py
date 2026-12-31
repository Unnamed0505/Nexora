#!/usr/bin/env python3
"""Install guest PiP hooks on AVPictureInPictureController and loaded subclasses."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch-pip-avkit-hook.py <LiveContainer source directory>")

root = Path(sys.argv[1]).resolve()
bootstrap = root / "LiveContainer/LCBootstrap.m"
source = bootstrap.read_text()

start_marker = "static void LCPiPInstallAVKitStateHooks(void) {\n"
end_marker = "static void LCPiPGuestDiagnosticsInstall(void) {\n"
if source.count(start_marker) != 1 or source.count(end_marker) != 1:
    raise SystemExit("PiP AVKit hook patch: expected one installer and one diagnostics entry point.")

start = source.index(start_marker)
end = source.index(end_marker, start)
if end <= start:
    raise SystemExit("PiP AVKit hook patch: invalid installer block boundaries.")

replacement = r"""
static BOOL LCPiPHooksInstalled = NO;
static void *LCPiPAVKitHandle = NULL;
static IMP LCPiPOriginalInitWithContentSource;
static IMP LCPiPOriginalInitWithPlayerLayer;
static IMP LCPiPOriginalAVPlayerViewControllerViewDidLoad;
static BOOL LCPiPAVPlayerViewControllerHookInstalled = NO;
static NSMutableDictionary<NSValue *, NSValue *> *LCPiPStartIMPs;
static NSMutableDictionary<NSValue *, NSValue *> *LCPiPStopIMPs;

static NSValue *LCPiPClassKey(Class cls) {
    return [NSValue valueWithPointer:(void *)cls];
}

static IMP LCPiPOriginalIMPForController(id controller, BOOL isStart) {
    NSMutableDictionary *implementations = isStart ? LCPiPStartIMPs : LCPiPStopIMPs;
    Class cls = object_getClass(controller);
    @synchronized (implementations) {
        while (cls) {
            NSValue *value = implementations[LCPiPClassKey(cls)];
            if (value) return (IMP)value.pointerValue;
            cls = class_getSuperclass(cls);
        }
    }
    return NULL;
}

static BOOL LCPiPIsSubclassOf(Class candidate, Class base) {
    for (Class cls = candidate; cls; cls = class_getSuperclass(cls)) {
        if (cls == base) return YES;
    }
    return NO;
}

static NSUInteger LCPiPHookOwnMethods(Class cls, SEL startSelector, SEL stopSelector) {
    unsigned int methodCount = 0;
    Method *methods = class_copyMethodList(cls, &methodCount);
    NSUInteger installed = 0;
    for (unsigned int i = 0; i < methodCount; i++) {
        SEL selector = method_getName(methods[i]);
        BOOL isStart = selector == startSelector;
        BOOL isStop = selector == stopSelector;
        if (!isStart && !isStop) continue;

        IMP current = method_getImplementation(methods[i]);
        IMP hook = isStart ? (IMP)LCPiPStartHook : (IMP)LCPiPStopHook;
        if (current == hook) continue;

        IMP original = method_getImplementation(methods[i]);
        NSMutableDictionary *implementations = isStart ? LCPiPStartIMPs : LCPiPStopIMPs;
        // Publish the original IMP before exposing the hook to other threads.
        @synchronized (implementations) {
            implementations[LCPiPClassKey(cls)] = [NSValue valueWithPointer:(void *)original];
        }
        method_setImplementation(methods[i], hook);
        if (isStart && cls == NSClassFromString(@"AVPictureInPictureController")) {
            LCPiPOriginalStart = original;
        } else if (isStop && cls == NSClassFromString(@"AVPictureInPictureController")) {
            LCPiPOriginalStop = original;
        }
        installed++;
    }
    free(methods);
    return installed;
}

static void LCPiPEnableAutomaticInlinePiP(AVPictureInPictureController *controller,
                                             NSString *initializer,
                                             NSString *sourceClass) {
    if (!controller) return;
    // The guest app uses automatic PiP on Home gesture; there is no in-app PiP button.
    // AVKit requires this opt-in for inline playback to enter PiP automatically.
    controller.canStartPictureInPictureAutomaticallyFromInline = YES;
    @synchronized (LCPiPTrackedControllers) {
        [LCPiPTrackedControllers addObject:controller];
    }
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-controller-created init=%@ controller=%p class=%@ possible=%d active=%d autoFromInline=%d source=%@",
        initializer, (void *)controller, NSStringFromClass(object_getClass(controller)),
        controller.isPictureInPicturePossible, controller.isPictureInPictureActive,
        controller.canStartPictureInPictureAutomaticallyFromInline, sourceClass]);
}

static BOOL LCPiPAutoStartAttemptedForResign = NO;

static void LCPiPAutoStartResetAfterForeground(void) {
    LCPiPAutoStartAttemptedForResign = NO;
    LCPiPGuestDiagnosticLog(@"pip-auto-start-reset-after-foreground");
}

static void LCPiPAutoStartGuestPiPOnWillResignActive(void) {
    if (!NSThread.isMainThread) {
        dispatch_async(dispatch_get_main_queue(), ^{
            LCPiPAutoStartGuestPiPOnWillResignActive();
        });
        return;
    }
    if (LCPiPRefreshGuestState()) {
        LCPiPGuestDiagnosticLog(@"pip-auto-start-skip-already-active");
        return;
    }
    if (LCPiPAutoStartAttemptedForResign) {
        LCPiPGuestDiagnosticLog(@"pip-auto-start-skip-already-requested");
        return;
    }

    NSArray<AVPictureInPictureController *> *controllers;
    @synchronized (LCPiPTrackedControllers) {
        controllers = LCPiPTrackedControllers.allObjects;
    }
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-auto-start-will-resign-active controllers=%lu",
        (unsigned long)controllers.count]);

    for (AVPictureInPictureController *controller in controllers) {
        if (controller.isPictureInPictureActive) continue;
        controller.canStartPictureInPictureAutomaticallyFromInline = YES;
        if (!controller.isPictureInPicturePossible) {
            LCPiPGuestDiagnosticLog([NSString stringWithFormat:
                @"pip-auto-start-not-possible controller=%p class=%@",
                (void *)controller, NSStringFromClass(object_getClass(controller))]);
            continue;
        }
        LCPiPAutoStartAttemptedForResign = YES;
        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"pip-auto-start-requested-on-will-resign-active controller=%p class=%@",
            (void *)controller, NSStringFromClass(object_getClass(controller))]);
        [controller startPictureInPicture];
        return;
    }
    LCPiPGuestDiagnosticLog(@"pip-auto-start-no-eligible-controller");
}

static id LCPiPInitWithContentSourceHook(AVPictureInPictureController *controller,
                                                SEL selector,
                                                AVPictureInPictureControllerContentSource *source) {
    id result = LCPiPOriginalInitWithContentSource
        ? ((id (*)(id, SEL, id))LCPiPOriginalInitWithContentSource)(controller, selector, source)
        : nil;
    if (result) LCPiPEnableAutomaticInlinePiP(result, @"initWithContentSource:", NSStringFromClass(object_getClass(source)));
    else LCPiPGuestDiagnosticLog(@"pip-controller-content-source-init-returned-nil");
    return result;
}

static id LCPiPInitWithPlayerLayerHook(AVPictureInPictureController *controller,
                                      SEL selector,
                                      AVPlayerLayer *playerLayer) {
    id result = LCPiPOriginalInitWithPlayerLayer
        ? ((id (*)(id, SEL, id))LCPiPOriginalInitWithPlayerLayer)(controller, selector, playerLayer)
        : nil;
    if (result) LCPiPEnableAutomaticInlinePiP(result, @"initWithPlayerLayer:", NSStringFromClass(object_getClass(playerLayer)));
    else LCPiPGuestDiagnosticLog(@"pip-controller-player-layer-init-returned-nil");
    return result;
}

static void LCPiPAVPlayerViewControllerViewDidLoadHook(AVPlayerViewController *controller, SEL selector) {
    if (LCPiPOriginalAVPlayerViewControllerViewDidLoad) {
        ((void (*)(id, SEL))LCPiPOriginalAVPlayerViewControllerViewDidLoad)(controller, selector);
    }

    // AVPlayerViewController owns these settings. Setting them only on the
    // lower-level AVPictureInPictureController does not configure this path.
    controller.allowsPictureInPicturePlayback = YES;
    controller.canStartPictureInPictureAutomaticallyFromInline = YES;

    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-player-view-controller-ready controller=%p player=%d allows=%d autoFromInline=%d",
        (void *)controller, controller.player != nil,
        controller.allowsPictureInPicturePlayback,
        controller.canStartPictureInPictureAutomaticallyFromInline]);
}

static BOOL LCPiPHookAVPlayerViewController(void) {
    Class playerControllerClass = NSClassFromString(@"AVPlayerViewController");
    if (!playerControllerClass) return NO;

    SEL selector = @selector(viewDidLoad);
    unsigned int count = 0;
    Method *ownMethods = class_copyMethodList(playerControllerClass, &count);
    Method ownMethod = NULL;
    for (unsigned int i = 0; i < count; i++) {
        if (method_getName(ownMethods[i]) == selector) {
            ownMethod = ownMethods[i];
            break;
        }
    }
    free(ownMethods);

    if (ownMethod) {
        IMP current = method_getImplementation(ownMethod);
        if (current != (IMP)LCPiPAVPlayerViewControllerViewDidLoadHook) {
            LCPiPOriginalAVPlayerViewControllerViewDidLoad =
                method_setImplementation(ownMethod, (IMP)LCPiPAVPlayerViewControllerViewDidLoadHook);
        }
    } else {
        Method inheritedMethod = class_getInstanceMethod(playerControllerClass, selector);
        if (!inheritedMethod) return NO;
        LCPiPOriginalAVPlayerViewControllerViewDidLoad = method_getImplementation(inheritedMethod);
        if (!class_addMethod(playerControllerClass, selector,
                             (IMP)LCPiPAVPlayerViewControllerViewDidLoadHook,
                             method_getTypeEncoding(inheritedMethod))) {
            LCPiPOriginalAVPlayerViewControllerViewDidLoad = NULL;
            return NO;
        }
    }

    LCPiPAVPlayerViewControllerHookInstalled =
        LCPiPOriginalAVPlayerViewControllerViewDidLoad != NULL;
    return LCPiPAVPlayerViewControllerHookInstalled;
}

static void LCPiPInstallAVKitStateHooks(void) {
    static dispatch_once_t initToken;
    dispatch_once(&initToken, ^{
        LCPiPTrackedControllers = [NSHashTable weakObjectsHashTable];
        LCPiPStartIMPs = [NSMutableDictionary dictionary];
        LCPiPStopIMPs = [NSMutableDictionary dictionary];
    });

    if (!LCPiPAVKitHandle) {
        dlerror();
        LCPiPAVKitHandle = dlopen(
            "/System/Library/Frameworks/AVKit.framework/AVKit",
            RTLD_NOW | RTLD_GLOBAL
        );
    }

    Class controllerClass = NSClassFromString(@"AVPictureInPictureController");
    if (!controllerClass) {
        const char *loadError = dlerror();
        NSString *errorText = loadError ? [NSString stringWithUTF8String:loadError] : @"(none)";
        LCPiPGuestDiagnosticLog([NSString stringWithFormat:
            @"pip-hook-class-missing avkitHandle=%d dlerror=%@",
            LCPiPAVKitHandle != NULL, errorText]);
        return;
    }

    SEL startSelector = NSSelectorFromString(@"startPictureInPicture");
    SEL stopSelector = NSSelectorFromString(@"stopPictureInPicture");
    Method contentSourceInit = class_getInstanceMethod(controllerClass, NSSelectorFromString(@"initWithContentSource:"));
    if (contentSourceInit && method_getImplementation(contentSourceInit) != (IMP)LCPiPInitWithContentSourceHook) {
        LCPiPOriginalInitWithContentSource = method_setImplementation(
            contentSourceInit, (IMP)LCPiPInitWithContentSourceHook
        );
        LCPiPGuestDiagnosticLog(@"pip-controller-content-source-init-hook-installed");
    }
    Method playerLayerInit = class_getInstanceMethod(controllerClass, NSSelectorFromString(@"initWithPlayerLayer:"));
    if (playerLayerInit && method_getImplementation(playerLayerInit) != (IMP)LCPiPInitWithPlayerLayerHook) {
        LCPiPOriginalInitWithPlayerLayer = method_setImplementation(
            playerLayerInit, (IMP)LCPiPInitWithPlayerLayerHook
        );
        LCPiPGuestDiagnosticLog(@"pip-controller-player-layer-init-hook-installed");
    }
    if (!LCPiPAVPlayerViewControllerHookInstalled) {
        BOOL installed = LCPiPHookAVPlayerViewController();
        if (installed) {
            LCPiPGuestDiagnosticLog(@"pip-player-view-controller-viewDidLoad-hook-installed");
        }
    }

    int capacity = objc_getClassList(NULL, 0);
    Class *classes = capacity > 0 ? calloc((size_t)capacity, sizeof(Class)) : NULL;
    int classCount = classes ? objc_getClassList(classes, capacity) : 0;
    NSUInteger newStartHooks = 0;
    NSUInteger newStopHooks = 0;

    // AVKit uses private subclasses on some OS releases. Hook each class's
    // own implementation; changing only the public base class misses overrides.
    for (int i = 0; i < classCount; i++) {
        Class candidate = classes[i];
        if (!LCPiPIsSubclassOf(candidate, controllerClass)) continue;
        unsigned int before = 0;
        Method *ownMethods = class_copyMethodList(candidate, &before);
        BOOL ownsStart = NO;
        BOOL ownsStop = NO;
        for (unsigned int j = 0; j < before; j++) {
            SEL selector = method_getName(ownMethods[j]);
            if (selector == startSelector) ownsStart = YES;
            if (selector == stopSelector) ownsStop = YES;
        }
        free(ownMethods);
        if (ownsStart) newStartHooks += LCPiPHookOwnMethods(candidate, startSelector, stopSelector);
        else if (ownsStop) newStopHooks += LCPiPHookOwnMethods(candidate, startSelector, stopSelector);
        else continue;
        // The helper handles both selectors when a class owns both. Count
        // actual installed implementations from the maps below.
    }
    free(classes);

    // Fallback for an implementation inherited from above the public class.
    if (LCPiPStartIMPs.count == 0) {
        Method method = class_getInstanceMethod(controllerClass, startSelector);
        if (method && method_getImplementation(method) != (IMP)LCPiPStartHook) {
            IMP original = method_getImplementation(method);
            @synchronized (LCPiPStartIMPs) {
                LCPiPStartIMPs[LCPiPClassKey(controllerClass)] = [NSValue valueWithPointer:(void *)original];
            }
            method_setImplementation(method, (IMP)LCPiPStartHook);
            LCPiPOriginalStart = original;
        }
    }
    if (LCPiPStopIMPs.count == 0) {
        Method method = class_getInstanceMethod(controllerClass, stopSelector);
        if (method && method_getImplementation(method) != (IMP)LCPiPStopHook) {
            IMP original = method_getImplementation(method);
            @synchronized (LCPiPStopIMPs) {
                LCPiPStopIMPs[LCPiPClassKey(controllerClass)] = [NSValue valueWithPointer:(void *)original];
            }
            method_setImplementation(method, (IMP)LCPiPStopHook);
            LCPiPOriginalStop = original;
        }
    }

    LCPiPHooksInstalled = LCPiPStartIMPs.count > 0;
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-hook-scan classCount=%d startClasses=%lu stopClasses=%lu newStart=%lu newStop=%lu",
        classCount, (unsigned long)LCPiPStartIMPs.count,
        (unsigned long)LCPiPStopIMPs.count,
        (unsigned long)newStartHooks, (unsigned long)newStopHooks]);
    if (LCPiPHooksInstalled) {
        LCPiPGuestDiagnosticLog(@"pip-hook-installed-public-and-private-classes");
    }
}

static void LCPiPScheduleAVKitHookRetry(NSUInteger remaining) {
    if (remaining == 0) return;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.25 * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{
        LCPiPInstallAVKitStateHooks();
        LCPiPScheduleAVKitHookRetry(remaining - 1);
    });
}

"""
source = source[:start] + replacement + source[end:]

# ARC requires an explicit ownership-qualified pointer for calloc storage.
class_array_line = "    Class *classes = capacity > 0 ? calloc((size_t)capacity, sizeof(Class)) : NULL;"
class_array_fixed = "    __unsafe_unretained Class *classes = capacity > 0 ? (__unsafe_unretained Class *)calloc((size_t)capacity, sizeof(Class)) : NULL;"
if source.count(class_array_line) != 1:
    raise SystemExit("PiP AVKit hook patch: expected exactly one Class array allocation to fix for ARC.")
source = source.replace(class_array_line, class_array_fixed, 1)
print("Patched ARC-safe Objective-C runtime class array allocation")

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one matching block, found {count}")
    source = source.replace(old, new, 1)
    print(f"Patched {label}")

replace_once(
    """static void LCPiPStartHook(AVPictureInPictureController *controller, SEL selector) {
    // Publish the transition before calling AVKit: startPictureInPicture can
    // trigger host backgrounding before AVKit reports isPictureInPictureActive.
    LCPiPWriteGuestStateValue(@"starting");
    @synchronized (LCPiPTrackedControllers) {
        [LCPiPTrackedControllers addObject:controller];
    }
    if (LCPiPOriginalStart) ((void (*)(id, SEL))LCPiPOriginalStart)(controller, selector);
    LCPiPScheduleGuestStateRefresh(controller, 24, 0.15);
}
""",
    """static IMP LCPiPOriginalIMPForController(id controller, BOOL isStart);

static void LCPiPStartHook(AVPictureInPictureController *controller, SEL selector) {
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-start-enter controller=%p class=%@ possible=%d active=%d",
        (void *)controller, NSStringFromClass(object_getClass(controller)),
        controller.isPictureInPicturePossible, controller.isPictureInPictureActive]);
    LCPiPWriteGuestStateValue(@"starting");
    @synchronized (LCPiPTrackedControllers) {
        [LCPiPTrackedControllers addObject:controller];
    }
    IMP original = LCPiPOriginalIMPForController(controller, YES);
    if (original) {
        ((void (*)(id, SEL))original)(controller, selector);
    } else {
        LCPiPGuestDiagnosticLog(@"pip-start-original-implementation-missing");
    }
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-start-return controller=%p possible=%d active=%d",
        (void *)controller, controller.isPictureInPicturePossible,
        controller.isPictureInPictureActive]);
    LCPiPScheduleGuestStateRefresh(controller, 8, 0.15);
}
""",
    "route PiP start through the original IMP for the actual runtime class"
)

replace_once(
    """static void LCPiPStopHook(AVPictureInPictureController *controller, SEL selector) {
    if (LCPiPOriginalStop) ((void (*)(id, SEL))LCPiPOriginalStop)(controller, selector);
    LCPiPScheduleGuestStateRefresh(controller, 8, 0.15);
}
""",
    """static void LCPiPStopHook(AVPictureInPictureController *controller, SEL selector) {
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-stop-enter controller=%p class=%@ possible=%d active=%d autoFromInline=%d",
        (void *)controller, NSStringFromClass(object_getClass(controller)),
        controller.isPictureInPicturePossible, controller.isPictureInPictureActive,
        controller.canStartPictureInPictureAutomaticallyFromInline]);
    // Capture the caller before invoking AVKit. This distinguishes an app-
    // initiated stop from AVKit cleanup after an unsuccessful PiP transition.
    NSArray<NSString *> *stopStack = NSThread.callStackSymbols;
    LCPiPGuestDiagnosticLog([NSString stringWithFormat:
        @"pip-stop-callstack controller=%p stack=%@",
        (void *)controller, [stopStack componentsJoinedByString:@" | "]]);
    IMP original = LCPiPOriginalIMPForController(controller, NO);
    if (original) ((void (*)(id, SEL))original)(controller, selector);
    LCPiPScheduleGuestStateRefresh(controller, 8, 0.15);
}
""",
    "route PiP stop through the original IMP for the actual runtime class"
)

replace_once(
    """        LCPiPInstallAVKitStateHooks();
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
""",
    """        LCPiPInstallAVKitStateHooks();
        LCPiPScheduleAVKitHookRetry(40);
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
        // AVKit must begin PiP while the host is still active. Waiting until
        // UIApplicationDidEnterBackgroundNotification is too late.
        [center addObserverForName:UIApplicationWillResignActiveNotification
                             object:nil queue:nil usingBlock:^(NSNotification *note) {
            LCPiPAutoStartGuestPiPOnWillResignActive();
        }];
        [center addObserverForName:UIApplicationDidBecomeActiveNotification
                             object:nil queue:nil usingBlock:^(NSNotification *note) {
            LCPiPAutoStartResetAfterForeground();
        }];
""",
    "rescan AVKit classes for late-loaded private controller subclasses"
)

for marker in (
    'objc_getClassList(NULL, 0)',
    'class_copyMethodList(candidate',
    'LCPiPOriginalIMPForController(controller, YES)',
    'LCPiPOriginalIMPForController(controller, NO)',
    'pip-hook-installed-public-and-private-classes',
    'LCPiPScheduleAVKitHookRetry(40);',
    'pip-player-view-controller-viewDidLoad-hook-installed',
    'controller.canStartPictureInPictureAutomaticallyFromInline = YES;',
    'controller.allowsPictureInPicturePlayback = YES;',
    'pip-auto-start-requested-on-will-resign-active',
    'UIApplicationWillResignActiveNotification',
    'LCPiPAutoStartGuestPiPOnWillResignActive();',
):
    if marker not in source:
        raise SystemExit(f"PiP AVKit hook preflight failed: missing {marker}")

bootstrap.write_text(source)
print("PASS: public and private AVKit controller implementations are hooked and rescanned.")
