#pragma once
#import <UIKit/UIKit.h>
#import <CoreLocation/CoreLocation.h>
#import <objc/runtime.h>

// The enhancer's location panel (class jdko) moves its map with an animated setRegion:
// after a search. After a long jump MapKit often ends that animation on a tile-less
// grid until the user zooms, so the chosen result stays invisible. Re-apply the same
// region (the plugin uses 1200 m) without animation once the plugin's own code has run.
//
// MapKit is deliberately not imported here. On this SDK the MapKit module does not
// auto-link MapKit itself while it does auto-link the private UIUtilities framework
// (absent from the SDK), so importing it breaks the dylib link. MapKit is already
// loaded in the process because the panel renders an MKMapView, so the class is
// resolved at runtime instead.
static const CLLocationDistance kBearLocationPanelRegionMeters=1200.0;
static const NSTimeInterval kBearLocationPanelRegionRetry=0.5;

// Minimal MapKit surface used below; matches the SDK declarations.
typedef struct {
    CLLocationDegrees latitudeDelta;
    CLLocationDegrees longitudeDelta;
} MKCoordinateSpan;
typedef struct {
    CLLocationCoordinate2D center;
    MKCoordinateSpan span;
} MKCoordinateRegion;
@interface MKMapView : UIView
- (void)setRegion:(MKCoordinateRegion)region animated:(BOOL)animated;
@end

// The panel class is private; declaring the hooked method keeps the
// Logos-generated @selector(...) warning-free.
@interface jdko : UIViewController
- (void)showPinAtCoordinate:(CLLocationCoordinate2D)coordinate animated:(BOOL)animated;
- (void)geocodeAddress:(NSString *)address;
- (void)setAddressSuggestions:(NSArray *)addressSuggestions;
- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath;
- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath;
- (void)refreshLocationLabel;
@end

static void BearRefitLocationPanelMap(id panel,CLLocationCoordinate2D coordinate) {
    if (!CLLocationCoordinate2DIsValid(coordinate)) return;
    Class mapViewClass=objc_getClass("MKMapView");
    if (!mapViewClass) return;
    MKMapView *mapView=nil;
    @try { mapView=[panel valueForKey:@"mapView"]; } @catch (__unused NSException *exception) { return; }
    if (![mapView isKindOfClass:mapViewClass]) return;
    MKCoordinateRegion region;
    region.center=coordinate;
    // Same span MKCoordinateRegionMakeWithDistance would produce: 1200 m each way
    // around the pin (111319.49 m per degree at the equator, scaled by cos(lat)).
    CLLocationDegrees metersPerDegree=111319.49079327358;
    region.span.latitudeDelta=kBearLocationPanelRegionMeters/metersPerDegree;
    region.span.longitudeDelta=kBearLocationPanelRegionMeters/(metersPerDegree*cos(coordinate.latitude*M_PI/180.0));
    dispatch_async(dispatch_get_main_queue(),^{ [mapView setRegion:region animated:NO]; });
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,(int64_t)(kBearLocationPanelRegionRetry*NSEC_PER_SEC)),
                   dispatch_get_main_queue(),^{ [mapView setRegion:region animated:NO]; });
    NSLog(@"[bluedXHook][LocationPanel] pin at %.5f,%.5f; region re-applied without animation",coordinate.latitude,coordinate.longitude);
}

// Reports whether the hook found its target; the selector is built from a string to stay warning-free.
static void BearLogLocationPanelFixStatus(void) {
    Class panelClass=objc_getClass("jdko");
    BOOL hooked=panelClass && class_getInstanceMethod(panelClass,NSSelectorFromString(@"showPinAtCoordinate:animated:"))!=NULL;
    NSLog(@"[bluedXHook][LocationPanel] map fix installed=%d",hooked);
}
