const propertyTypes:Record<string,string>={apartment:"Квартира",flat:"Квартира",house:"Дом",land:"Земельный участок",commercial:"Коммерческая недвижимость"};
const dealTypes:Record<string,string>={sale:"Продажа",rent:"Долгосрочная аренда"};
const sources:Record<string,string>={avito:"Авито",youla:"Юла",cian:"ЦИАН",domclick:"Домклик",yandex:"Яндекс Недвижимость",metrapi:"Metrapi"};
const sellers:Record<string,string>={private_owner:"Собственник",agent:"Агент",agency:"Агентство",developer:"Застройщик",unknown:"Продавец не подтверждён"};
const banks:Record<string,string>={sberbank:"Сбербанк",tbank:"Т-Банк",vtb:"ВТБ",alfa:"Альфа-Банк",gazprombank:"Газпромбанк",raiffeisen:"Райффайзенбанк",other:"Другой банк"};

export function propertyTypeLabel(value?:string|null):string{return value?(propertyTypes[value]??value):"—"}
export function dealTypeLabel(value?:string|null):string{return value?(dealTypes[value]??value):"—"}
export function sourceLabel(value?:string|null):string{return value?(sources[value]??value):"—"}
export function sellerTypeLabel(value?:string|null):string{return value?(sellers[value]??value):"Не подтверждён"}
export function bankLabel(value?:string|null):string{return value?(banks[value]??value):"—"}

const filterNames:Record<string,string>={
 city:"Город",region:"Регион",address:"Адрес",property_type:"Тип объекта",deal_type:"Сделка",
 rooms:"Комнат",min_price:"Цена от",max_price:"Цена до",min_area:"Площадь от",max_area:"Площадь до",
 year_from:"Год постройки от",year_to:"Год постройки до",source:"Площадка",seller_type:"Продавец",
 government:"Подходит под ГОС",latitude:"Широта",longitude:"Долгота",radius_km:"Радиус, км"
};
export function displayFilterName(key:string):string{return filterNames[key]??key}
export function displayFilterValue(key:string,value:unknown):string{
 const raw=String(value??"");
 if(key==="property_type")return propertyTypes[raw]??raw;
 if(key==="deal_type")return dealTypes[raw]??raw;
 if(key==="source")return sources[raw]??raw;
 if(key==="seller_type")return sellers[raw]??raw;
 if(key==="government")return raw==="true"?"Да":raw==="false"?"Нет":raw;
 return raw;
}
