#import <AVFoundation/AVFoundation.h>
#import <AudioToolbox/AudioFile.h>
#include <stdbool.h>

// Poll authorization instead of capturing Rust state in the asynchronous block.
// The user may dismiss the prompt after the caller has already cancelled.
int oa_microphone_permission(bool prompt) {
    @autoreleasepool {
        if (@available(macOS 10.14, *)) {
            AVAuthorizationStatus status = [AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio];
            if (status == AVAuthorizationStatusAuthorized) return 1;
            if (status != AVAuthorizationStatusNotDetermined) return -1;
            if (prompt) {
                [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio
                                         completionHandler:^(BOOL granted) { (void)granted; }];
            }
            return 0;
        }
        return -2;
    }
}

void *oa_microphone_start(const char *path) {
    @autoreleasepool {
        if (@available(macOS 10.14, *)) {
            NSURL *url = [NSURL fileURLWithFileSystemRepresentation:path isDirectory:NO relativeToURL:nil];
            NSDictionary *settings = @{
                AVAudioFileTypeKey: @(kAudioFileWAVEType),
                AVFormatIDKey: @(kAudioFormatLinearPCM),
                AVSampleRateKey: @16000.0,
                AVNumberOfChannelsKey: @1,
                AVLinearPCMBitDepthKey: @16,
                AVLinearPCMIsBigEndianKey: @NO,
                AVLinearPCMIsFloatKey: @NO,
            };
            @try {
                AVAudioRecorder *recorder = [[AVAudioRecorder alloc] initWithURL:url settings:settings error:NULL];
                if ([recorder record]) return (__bridge_retained void *)recorder;
            } @catch (NSException *exception) {
                return NULL;
            }
        }
        return NULL;
    }
}

bool oa_microphone_stop(void *handle) {
    @autoreleasepool {
        AVAudioRecorder *recorder = (__bridge_transfer AVAudioRecorder *)handle;
        @try {
            bool active = recorder.isRecording;
            [recorder stop];
            return active;
        } @catch (NSException *exception) {
            return false;
        }
    }
}
