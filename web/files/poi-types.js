// What a point of the map is called in Vietnamese, by the subclass and the class it has in the OpenMapTiles tiles.
const TYPES = {
  hospital: 'Bệnh viện', clinic: 'Phòng khám', doctors: 'Phòng khám', dentist: 'Nha khoa', pharmacy: 'Nhà thuốc', veterinary: 'Thú y',
  school: 'Trường học', kindergarten: 'Trường mầm non', college: 'Trường cao đẳng', university: 'Trường đại học', library: 'Thư viện',
  townhall: 'Trụ sở cơ quan', town_hall: 'Trụ sở cơ quan', police: 'Công an', courthouse: 'Tòa án', post_office: 'Bưu điện', post: 'Bưu điện',
  fire_station: 'Phòng cháy chữa cháy', embassy: 'Đại sứ quán', diplomatic: 'Cơ quan ngoại giao', community_centre: 'Nhà văn hóa', office: 'Văn phòng',
  bank: 'Ngân hàng', atm: 'Cây ATM', fuel: 'Cây xăng', charging_station: 'Trạm sạc xe điện', parking: 'Bãi đỗ xe', car_wash: 'Rửa xe',
  car_repair: 'Sửa ô tô', motorcycle: 'Xe máy', motorcycle_repair: 'Sửa xe máy', motorcycle_parking: 'Bãi đỗ xe máy', bicycle: 'Xe đạp', car: 'Ô tô',
  bus_station: 'Bến xe', bus_stop: 'Trạm xe buýt', bus: 'Bến xe, trạm xe buýt', station: 'Ga', halt: 'Ga', railway: 'Ga', subway: 'Ga tàu điện',
  subway_entrance: 'Lối vào ga', tram_stop: 'Ga', ferry_terminal: 'Bến phà, bến tàu', harbor: 'Bến cảng', marina: 'Bến du thuyền',
  aerialway: 'Cáp treo', airfield: 'Sân bay', toll_booth: 'Trạm thu phí', border_control: 'Cửa khẩu',
  marketplace: 'Chợ', supermarket: 'Siêu thị', mall: 'Trung tâm thương mại', department_store: 'Trung tâm thương mại', convenience: 'Cửa hàng tiện lợi',
  grocery: 'Tạp hóa', bakery: 'Tiệm bánh', clothes: 'Quần áo', clothing_store: 'Quần áo', shoes: 'Giày dép', electronics: 'Điện tử', mobile_phone: 'Điện thoại',
  hairdresser: 'Cắt tóc', beauty: 'Làm đẹp', books: 'Nhà sách', jewelry: 'Vàng bạc, trang sức', hardware: 'Vật tư', furniture: 'Nội thất',
  laundry: 'Giặt là', shop: 'Cửa hàng', alcohol_shop: 'Cửa hàng rượu', butcher: 'Hàng thịt', florist: 'Hàng hoa', optician: 'Kính mắt',
  restaurant: 'Nhà hàng, quán ăn', fast_food: 'Đồ ăn nhanh', cafe: 'Quán cà phê', bar: 'Quán bar', pub: 'Quán bia, quán rượu', beer: 'Quán bia, quán rượu',
  ice_cream: 'Quán kem', food_court: 'Khu ẩm thực',
  hotel: 'Khách sạn', guest_house: 'Nhà nghỉ', hostel: 'Nhà trọ du lịch', motel: 'Nhà nghỉ', lodging: 'Nơi lưu trú', camp_site: 'Khu cắm trại', campsite: 'Khu cắm trại',
  place_of_worship: 'Nơi thờ tự', monastery: 'Tu viện', cemetery: 'Nghĩa trang', grave_yard: 'Nghĩa trang',
  attraction: 'Điểm tham quan', viewpoint: 'Điểm ngắm cảnh', museum: 'Bảo tàng', gallery: 'Phòng tranh', art_gallery: 'Phòng tranh', artwork: 'Tác phẩm nghệ thuật',
  monument: 'Tượng đài', memorial: 'Đài tưởng niệm', castle: 'Di tích', ruins: 'Di tích', archaeological_site: 'Di tích khảo cổ', information: 'Thông tin du lịch',
  theme_park: 'Công viên giải trí', zoo: 'Vườn thú', aquarium: 'Thủy cung', theatre: 'Nhà hát', cinema: 'Rạp chiếu phim', arts_centre: 'Trung tâm nghệ thuật', music: 'Âm nhạc',
  park: 'Công viên', garden: 'Vườn', playground: 'Sân chơi', stadium: 'Sân vận động', sports_centre: 'Trung tâm thể thao', pitch: 'Sân thể thao',
  swimming_pool: 'Bể bơi', swimming: 'Bể bơi', golf: 'Sân gôn', golf_course: 'Sân gôn', toilets: 'Nhà vệ sinh', drinking_water: 'Nước uống', shelter: 'Chỗ trú', recycling: 'Điểm tái chế'
}
// Tiles have other things than points, under these layer names.
const LAYERS = { aerodrome_label: 'Sân bay', transportation_name: 'Đường', waterway: 'Sông, kênh', water_name: 'Sông, hồ, biển' }

/** '' when there is no word for it. */
export function describe (layer, { class: kind, subclass }) {
  return LAYERS[layer] ?? TYPES[subclass] ?? TYPES[kind] ?? ''
}
