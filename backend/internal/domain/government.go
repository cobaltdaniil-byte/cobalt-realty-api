package domain
func GovernmentEligible(propertyType,dealType string,rooms,yearBuilt *int,sellerType string,currentYear int)bool{return propertyType=="apartment"&&dealType=="sale"&&rooms!=nil&&*rooms==1&&yearBuilt!=nil&&*yearBuilt>=2000&&*yearBuilt<=currentYear&&sellerType=="private_owner"}
