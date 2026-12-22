#pragma once
#import <UIKit/UIKit.h>
#import <AVFoundation/AVFoundation.h>
#import <UserNotifications/UserNotifications.h>

// Background keep-alive for message notifications (the hooks that keep Blued's connections up in the
// background live in %group BXMessageNotify in bluedXHookDylib.xm).
//
// Silent audio keeps the process running while Blued is in the background; the original app already
// declares the `audio` UIBackgroundMode. All audio objects belong to one serial queue. A heartbeat
// timer restarts the audio if the system stopped it and keeps pushing a "keep-alive lost" local
// notification kBearKeepAliveWatchdogLead seconds into the future: if the process is suspended or
// killed the timer stops and that notification finally fires.

static NSString * const kBearKeepAliveEnabledKey=@"BearKeepAliveEnabled";
static NSString * const kBearKeepAliveWatchdogId=@"bear.keepalive.watchdog";
static const NSTimeInterval kBearKeepAliveHeartbeatInterval=15.0;
static const NSTimeInterval kBearKeepAliveWatchdogLead=60.0;

// Written as YES on first launch (see BearKeepAliveInstall); the plugin's settings page shows and flips this same
// key through boolForKey:, so the stored value has to be the single source of truth.
static BOOL BearKeepAliveEnabled(void) {
    return [NSUserDefaults.standardUserDefaults boolForKey:kBearKeepAliveEnabledKey];
}

// Private engine class hooked in bluedXHookDylib.xm; declared so Logos' generated @selector(...) stays warning-free.
@interface GJIMEngine : NSObject
- (void)p_didEnterBackground:(id)notification;
- (void)p_willEnterForeground:(id)notification;
@end

static _Atomic(BOOL) sBearKeepAliveActive;
static BOOL sBearKeepAliveOwnsSession;
static BOOL sBearKeepAliveAudioRunning;
static AVAudioEngine *sBearKeepAliveEngine;
static AVAudioPlayerNode *sBearKeepAlivePlayer;
static dispatch_source_t sBearKeepAliveTimer;
static AVAudioSessionCategory sBearKeepAliveSavedCategory;
static AVAudioSessionMode sBearKeepAliveSavedMode;
static AVAudioSessionCategoryOptions sBearKeepAliveSavedOptions;

static dispatch_queue_t BearKeepAliveQueue(void) {
    static dispatch_queue_t queue;
    static dispatch_once_t once;
    dispatch_once(&once,^{ queue=dispatch_queue_create("bear.keepalive.audio",DISPATCH_QUEUE_SERIAL); });
    return queue;
}

// Logs a failure only when its text changes, since the heartbeat retries every 15 seconds.
static void BearKeepAliveLogFailure(NSString *message) {
    static NSString *last;
    if (last && [last isEqualToString:message]) return;
    last=[message copy];
    NSLog(@"[bluedXHook][KeepAlive] %@",message);
}

// Runs on BearKeepAliveQueue. Returns YES when silence is playing.
static BOOL BearKeepAliveStartAudio(void) {
    AVAudioSession *session=AVAudioSession.sharedInstance;
    NSError *error=nil;
    if (!sBearKeepAliveOwnsSession) {
        AVAudioSessionCategory category=session.category;
        // Recording, call and multi-route setups mean Blued is using audio itself; leave those alone.
        if (category==AVAudioSessionCategoryPlayAndRecord || category==AVAudioSessionCategoryRecord ||
            category==AVAudioSessionCategoryMultiRoute) {
            BearKeepAliveLogFailure([NSString stringWithFormat:@"audio session in use (category %ld), not taken over",(long)category]);
            return NO;
        }
        sBearKeepAliveSavedCategory=category;
        sBearKeepAliveSavedMode=session.mode;
        sBearKeepAliveSavedOptions=session.categoryOptions;
        // mixWithOthers: never interrupt music that another app is playing.
        [session setCategory:AVAudioSessionCategoryPlayback mode:AVAudioSessionModeDefault
                    options:AVAudioSessionCategoryOptionMixWithOthers error:&error];
        if (!error) [session setActive:YES error:&error];
        if (error) {
            BearKeepAliveLogFailure([NSString stringWithFormat:@"audio session failed: %@",error.localizedDescription]);
            [session setCategory:sBearKeepAliveSavedCategory mode:sBearKeepAliveSavedMode options:sBearKeepAliveSavedOptions error:nil];
            return NO;
        }
        sBearKeepAliveOwnsSession=YES;
    }
    AVAudioEngine *engine=[[AVAudioEngine alloc] init];
    AVAudioPlayerNode *player=[[AVAudioPlayerNode alloc] init];
    [engine attachNode:player];
    AVAudioFormat *format=[[AVAudioFormat alloc] initStandardFormatWithSampleRate:44100.0 channels:1];
    [engine connect:player to:engine.mainMixerNode format:format];
    // One second of zero samples, looped.
    AVAudioPCMBuffer *silence=[[AVAudioPCMBuffer alloc] initWithPCMFormat:format frameCapacity:44100];
    silence.frameLength=44100;
    if (silence.floatChannelData) memset(silence.floatChannelData[0],0,44100*sizeof(float));
    [player scheduleBuffer:silence atTime:nil options:AVAudioPlayerNodeBufferLoops completionHandler:nil];
    player.volume=0.0;
    [engine prepare];
    [engine startAndReturnError:&error];
    if (error) {
        BearKeepAliveLogFailure([NSString stringWithFormat:@"engine failed: %@",error.localizedDescription]);
        return NO;
    }
    [player play];
    sBearKeepAliveEngine=engine;
    sBearKeepAlivePlayer=player;
    NSLog(@"[bluedXHook][KeepAlive] audio started (engine)");
    return YES;
}

// Runs on BearKeepAliveQueue.
static void BearKeepAliveStopAudio(void) {
    [sBearKeepAlivePlayer stop];
    [sBearKeepAliveEngine stop];
    sBearKeepAlivePlayer=nil;
    sBearKeepAliveEngine=nil;
    sBearKeepAliveAudioRunning=NO;
    if (!sBearKeepAliveOwnsSession) return;
    AVAudioSession *session=AVAudioSession.sharedInstance;
    // Put the session back only if it is still exactly as we left it; otherwise Blued took it over
    // meanwhile (for example a live room playing in the background) and must keep control of it.
    if (session.category==AVAudioSessionCategoryPlayback && session.mode==AVAudioSessionModeDefault &&
        session.categoryOptions==AVAudioSessionCategoryOptionMixWithOthers) {
        [session setCategory:sBearKeepAliveSavedCategory mode:sBearKeepAliveSavedMode options:sBearKeepAliveSavedOptions error:nil];
        [session setActive:NO withOptions:0 error:nil];
    }
    sBearKeepAliveOwnsSession=NO;
}

// Runs on BearKeepAliveQueue.
static void BearKeepAliveArmWatchdog(void) {
    UNMutableNotificationContent *content=[[UNMutableNotificationContent alloc] init];
    content.title=@"雾中人后台保活已失效";
    content.body=@"消息提醒可能收不到，重新打开雾中人即可恢复。";
    content.sound=UNNotificationSound.defaultSound;
    content.threadIdentifier=@"bear.keepalive";
    content.userInfo=@{@"bearSource":@"keepalive"};
    UNNotificationTrigger *trigger=[UNTimeIntervalNotificationTrigger triggerWithTimeInterval:kBearKeepAliveWatchdogLead repeats:NO];
    UNNotificationRequest *request=[UNNotificationRequest requestWithIdentifier:kBearKeepAliveWatchdogId content:content trigger:trigger];
    UNUserNotificationCenter *center=UNUserNotificationCenter.currentNotificationCenter;
    [center removePendingNotificationRequestsWithIdentifiers:@[kBearKeepAliveWatchdogId]];
    [center addNotificationRequest:request withCompletionHandler:nil];
}

// Runs on BearKeepAliveQueue every kBearKeepAliveHeartbeatInterval seconds while in the background.
static void BearKeepAliveHeartbeat(void) {
    if (!sBearKeepAliveActive) return;
    BOOL running=sBearKeepAliveEngine.isRunning && sBearKeepAlivePlayer.isPlaying;
    if (!running) {
        // The system or the app's own audio code stopped it; take it back.
        BearKeepAliveStopAudio();
        BearKeepAliveStartAudio();
        running=sBearKeepAliveEngine.isRunning && sBearKeepAlivePlayer.isPlaying;
    }
    if (running!=sBearKeepAliveAudioRunning) {
        sBearKeepAliveAudioRunning=running;
        NSLog(@"[bluedXHook][KeepAlive] heartbeat: audio=%@",running?@"running":@"stopped");
    }
    BearKeepAliveArmWatchdog();
}

// Main thread, when the app enters the background.
static void BearKeepAliveStart(void) {
    // The switch can only be changed in the foreground, so checking here is enough.
    if (!BearKeepAliveEnabled()) return;
    if (sBearKeepAliveActive) return;
    sBearKeepAliveActive=YES;
    NSLog(@"[bluedXHook][KeepAlive] start");
    // Hold the process a little longer in case the engine is slow to start.
    __block UIBackgroundTaskIdentifier task=[UIApplication.sharedApplication beginBackgroundTaskWithName:@"BearKeepAliveStart" expirationHandler:^{
        if (task==UIBackgroundTaskInvalid) return;
        [UIApplication.sharedApplication endBackgroundTask:task];
        task=UIBackgroundTaskInvalid;
    }];
    dispatch_async(BearKeepAliveQueue(),^{
        BearKeepAliveStartAudio();
        dispatch_async(dispatch_get_main_queue(),^{
            if (task==UIBackgroundTaskInvalid) return;
            [UIApplication.sharedApplication endBackgroundTask:task];
            task=UIBackgroundTaskInvalid;
        });
        dispatch_source_t timer=dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER,0,0,BearKeepAliveQueue());
        dispatch_source_set_timer(timer,dispatch_time(DISPATCH_TIME_NOW,0),
                                  (int64_t)(kBearKeepAliveHeartbeatInterval*NSEC_PER_SEC),2*NSEC_PER_SEC);
        dispatch_source_set_event_handler(timer,^{ BearKeepAliveHeartbeat(); });
        dispatch_resume(timer);
        sBearKeepAliveTimer=timer;
    });
}

// Main thread, when the app returns to the foreground.
static void BearKeepAliveStop(void) {
    if (!sBearKeepAliveActive) return;
    sBearKeepAliveActive=NO;
    if (sBearKeepAliveTimer) {
        dispatch_source_cancel(sBearKeepAliveTimer);
        sBearKeepAliveTimer=nil;
    }
    // Queued behind any heartbeat still running, so the watchdog cannot be re-armed afterwards.
    dispatch_async(BearKeepAliveQueue(),^{
        BearKeepAliveStopAudio();
        UNUserNotificationCenter *center=UNUserNotificationCenter.currentNotificationCenter;
        [center removePendingNotificationRequestsWithIdentifiers:@[kBearKeepAliveWatchdogId]];
        [center removeDeliveredNotificationsWithIdentifiers:@[kBearKeepAliveWatchdogId]];
    });
    NSLog(@"[bluedXHook][KeepAlive] stop");
}

// Called once from the %ctor in bluedXHookDylib.xm.
static void BearKeepAliveInstall(void) {
    NSUserDefaults *defaults=NSUserDefaults.standardUserDefaults;
    if (![defaults objectForKey:kBearKeepAliveEnabledKey]) [defaults setBool:YES forKey:kBearKeepAliveEnabledKey];
    NSNotificationCenter *center=NSNotificationCenter.defaultCenter;
    NSOperationQueue *main=NSOperationQueue.mainQueue;
    [center addObserverForName:UIApplicationDidEnterBackgroundNotification object:nil queue:main
                    usingBlock:^(NSNotification *note){ BearKeepAliveStart(); }];
    [center addObserverForName:UIApplicationWillEnterForegroundNotification object:nil queue:main
                    usingBlock:^(NSNotification *note){ BearKeepAliveStop(); }];
    NSLog(@"[bluedXHook][KeepAlive] installed enabled=%d",BearKeepAliveEnabled());
}

