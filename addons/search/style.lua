-- What to import: the Nominatim style named by SEARCH_STYLE, plus the islands. DO NOT REMOVE: every style
-- but `full` leaves out archipelagos, islands and islets, so Hoang Sa and Truong Sa would not be found.
local flex = require('flex-base')

flex.load_topic(os.getenv('SEARCH_STYLE'))
flex.modify_main_tags{place = {archipelago = 'always', island = 'always', islet = 'always'}}

return flex
