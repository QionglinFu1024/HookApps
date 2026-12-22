#pragma once
#import <UIKit/UIKit.h>
#import <CoreLocation/CoreLocation.h>
#import <objc/runtime.h>
#import <objc/message.h>

// Include-order dependency: this header must come after BearInternalTestAccess.h
// (it reads BearLocationPanelReadsRealCoordinates) and after BearLocationPanelMapFix.h
// (it uses the local jdko / showPinAtCoordinate: declarations); bluedXHookDylib.xm
// imports them in exactly that order.

// The plugin geocodes with a bare geocodeAddressString:, so Apple returns same-named places from all over
// the country in an arbitrary order. Bias the query to the area the map is showing, sort the results by
// distance from that centre, and tell the user when nothing local was found.
static const CLLocationDistance kBearSearchLocalRadius=100000.0;
static NSString * const kBearSearchFallbackHint=@"当前城市未搜索到结果，为您推荐以下位置";

static CLLocationDistance BearDistanceMeters(CLLocationCoordinate2D a,CLLocationCoordinate2D b) {
    const double earthRadius=6371000.0, deg=M_PI/180.0;
    double dLat=(b.latitude-a.latitude)*deg, dLon=(b.longitude-a.longitude)*deg;
    double lat1=a.latitude*deg, lat2=b.latitude*deg;
    double h=sin(dLat/2)*sin(dLat/2)+cos(lat1)*cos(lat2)*sin(dLon/2)*sin(dLon/2);
    return 2*earthRadius*asin(MIN(1.0,sqrt(h)));
}

// Reads a result's true coordinate: the flag makes the plugin's coordinate hook step aside for this call.
static CLLocationCoordinate2D BearRealCoordinateOfPlacemark(id placemark) {
    CLLocationCoordinate2D coordinate=kCLLocationCoordinate2DInvalid;
    if (![placemark isKindOfClass:CLPlacemark.class]) return coordinate;
    BearLocationPanelReadsRealCoordinates=YES;
    @try {
        // Typed receiver: an untyped `location` send collides with UIKit's NSTextRange location property.
        CLLocation *placemarkLocation=[(CLPlacemark *)placemark location];
        coordinate=[placemarkLocation coordinate];
    }
    @finally { BearLocationPanelReadsRealCoordinates=NO; }
    return coordinate;
}

// Rejects the invalid marker and the (0,0) spot a map view reports before it has been positioned.
static BOOL BearUsableCoordinate(CLLocationCoordinate2D coordinate) {
    return CLLocationCoordinate2DIsValid(coordinate) && !(fabs(coordinate.latitude)<1.0 && fabs(coordinate.longitude)<1.0);
}

// Where a search is anchored. While the panel is simulating, the simulated position is the reference; with the
// switch off (for example after the panel's "真实位置" button) the map is showing the real position, so use its
// centre. Reading the map centre unconditionally is wrong: panning or zooming moves it away from the current city.
static CLLocationCoordinate2D BearLocationPanelSearchCentre(id panel) {
    CLLocationCoordinate2D centre=kCLLocationCoordinate2DInvalid;
    NSUserDefaults *defaults=NSUserDefaults.standardUserDefaults;
    if ([defaults boolForKey:@"LocationSpoofingEnabled"])
        centre=CLLocationCoordinate2DMake([defaults doubleForKey:@"latitude"],[defaults doubleForKey:@"longitude"]);
    if (BearUsableCoordinate(centre)) return centre;
    id mapView=nil;
    @try { mapView=[panel valueForKey:@"mapView"]; } @catch (__unused NSException *exception) { return kCLLocationCoordinate2DInvalid; }
    if (![mapView isKindOfClass:NSClassFromString(@"MKMapView")]) return kCLLocationCoordinate2DInvalid;
    centre=((CLLocationCoordinate2D (*)(id,SEL))objc_msgSend)(mapView,NSSelectorFromString(@"centerCoordinate"));
    return BearUsableCoordinate(centre) ? centre : kCLLocationCoordinate2DInvalid;
}

static UIView *BearSearchHintView(CGFloat width) {
    UILabel *label=[[UILabel alloc] initWithFrame:CGRectMake(0,0,MAX(width,0),36)];
    label.autoresizingMask=UIViewAutoresizingFlexibleWidth;
    label.font=[UIFont systemFontOfSize:13];
    label.textColor=[UIColor grayColor];
    label.textAlignment=NSTextAlignmentCenter;
    label.text=kBearSearchFallbackHint;
    return label;
}

static void BearShowLocationPanelSearchFailed(id panel) {
    if (![panel isKindOfClass:UIViewController.class]) return;
    UIAlertController *alert=[UIAlertController alertControllerWithTitle:@"搜索失败"
        message:@"未能找到匹配的位置" preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:@"好的" style:UIAlertActionStyleDefault handler:nil]];
    [(UIViewController *)panel presentViewController:alert animated:YES completion:nil];
}

// Orders results (local first, by distance), feeds them to the plugin's list the same way its own geocode
// completion does, and shows the pin on the nearest one.
static void BearApplyLocationPanelResults(id panel,NSArray<CLPlacemark *> *placemarks,CLLocationCoordinate2D center) {
    NSMutableArray *near=[NSMutableArray array];     // dictionaries: placemark + distance
    NSMutableArray *far=[NSMutableArray array];      // CLPlacemark
    NSMutableArray *lines=[NSMutableArray array];    // one "name=lat,lon(km)" line per result
    for (CLPlacemark *placemark in placemarks) {
        CLLocationCoordinate2D coordinate=BearRealCoordinateOfPlacemark(placemark);
        if (!CLLocationCoordinate2DIsValid(coordinate)) continue;
        CLLocationDistance meters=CLLocationCoordinate2DIsValid(center) ? BearDistanceMeters(center,coordinate) : (CLLocationDistance)DBL_MAX;
        [lines addObject:meters==DBL_MAX ? @"far" : [NSString stringWithFormat:@"%@=%.5f,%.5f(%.1fkm)",placemark.name ?: @"-",coordinate.latitude,coordinate.longitude,meters/1000.0]];
        if (meters<=kBearSearchLocalRadius) [near addObject:@{@"placemark":placemark,@"distance":@(meters)}];
        else [far addObject:placemark];
    }
    [near sortUsingComparator:^NSComparisonResult(NSDictionary *a,NSDictionary *b) {
        return [a[@"distance"] compare:b[@"distance"]];
    }];
    NSMutableArray *ordered=[[near valueForKey:@"placemark"] mutableCopy];
    [ordered addObjectsFromArray:far];
    NSLog(@"[bluedXHook][LocationPanel] search results: local=%lu otherCity=%lu centre=%.5f,%.5f details=%@",
          (unsigned long)near.count,(unsigned long)far.count,center.latitude,center.longitude,lines);
    if (!ordered.count) { BearShowLocationPanelSearchFailed(panel); return; }
    UITableView *table=nil;
    @try {
        [panel setValue:ordered forKey:@"addressSuggestions"];
        table=[panel valueForKey:@"suggestionTableView"];
    } @catch (__unused NSException *exception) { return; }
    if ([table isKindOfClass:UITableView.class]) {
        table.tableHeaderView=near.count ? nil : BearSearchHintView(CGRectGetWidth(table.frame));
        [table reloadData];
        table.hidden=NO;
    }
    CLLocationCoordinate2D first=BearRealCoordinateOfPlacemark(ordered.firstObject);
    ((void (*)(id,SEL,CLLocationCoordinate2D,BOOL))objc_msgSend)(panel,@selector(showPinAtCoordinate:animated:),first,YES);
}

// Returns NO when it could not take over, so the caller runs the plugin's own search.
static BOOL BearSearchLocationPanel(id panel,NSString *address) {
    if (![address isKindOfClass:NSString.class] || !address.length) return NO;
    CLGeocoder *geocoder=nil;
    @try {
        geocoder=[panel valueForKey:@"geocoder"];
        if (![geocoder isKindOfClass:CLGeocoder.class]) {
            geocoder=[[CLGeocoder alloc] init];
            [panel setValue:geocoder forKey:@"geocoder"];
        }
    } @catch (__unused NSException *exception) { return NO; }
    CLLocationCoordinate2D centre=BearLocationPanelSearchCentre(panel);
    [geocoder cancelGeocode];
    void (^apply)(NSArray *)=^(NSArray *results) {
        dispatch_async(dispatch_get_main_queue(),^{ BearApplyLocationPanelResults(panel,results ?: NSArray.array,centre); });
    };
    if (CLLocationCoordinate2DIsValid(centre)) {
        // inRegion: is only a hint to the geocoder, so the local/other-city split is done by distance above;
        // if nothing comes back with the hint, retry without it so far-away matches are still offered.
        // The circularRegionWithCenter: convenience constructor is not declared in this SDK's headers.
        CLRegion *bias=[[CLCircularRegion alloc] initWithCenter:centre radius:kBearSearchLocalRadius identifier:@"bear.location.search"];
        [geocoder geocodeAddressString:address inRegion:bias completionHandler:^(NSArray<CLPlacemark *> *placemarks,NSError *error) {
            if (placemarks.count) apply(placemarks);
            else [geocoder geocodeAddressString:address completionHandler:^(NSArray<CLPlacemark *> *fallback,NSError *error2) { apply(fallback); }];
        }];
    } else {
        [geocoder geocodeAddressString:address completionHandler:^(NSArray<CLPlacemark *> *placemarks,NSError *error) { apply(placemarks); }];
    }
    NSLog(@"[bluedXHook][LocationPanel] search \"%@\" centre=%.5f,%.5f",address,centre.latitude,centre.longitude);
    return YES;
}
