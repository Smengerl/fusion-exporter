import os.path

app_name = 'Auto GitHub Exporter'
company_name = "smengerl on github"



# Flag that indicates to run in Debug mode or not. When running in Debug mode
# more information is written to the Text Command window. Generally, it's useful
# to set this to True while developing an add-in and set it to False when you
# are ready to distribute it.
DEBUG = True

GROUP_PREFERENCES = 'AutoExporterPreferences'

EXPORT_STL_KEY = 'export_stl'
STL_SUB_PATH_KEY = 'stl_sub_path'
EXPORT_PNG_KEY = 'export_png'
PNG_SUB_PATH_KEY = 'png_sub_path'
EXPORT_ZSB_KEY = 'export_zsb'
ZSB_SUB_PATH_KEY = 'zsb_sub_path'
EXPORT_FULL_ZSB_KEY = 'export_full_zsb'
EXPORT_FULL_ZSB_NAME_KEY = 'export_full_zsb_name'
IMAGE_WIDTH_KEY = 'image_width'
IMAGE_HEIGHT_KEY = 'image_height'
VISUALIZATION_MODE_KEY = 'visualization_mode'
ZOOM_TO_FIT_KEY = 'zoom_to_fit_each_image'
TRANSPARENT_BACKGROUND_KEY = 'transparent_background'
ORIENT_KEY = 'orient_to_print_bed'
EXPORT_RENDER_KEY = 'export_renderings'
RENDER_SUB_PATH_KEY = 'render_sub_path'
RENDER_WIDTH_KEY = 'render_width'
RENDER_HEIGHT_KEY = 'render_height'
RENDER_QUALITY_KEY = 'render_quality'
RENDER_TRANSPARENT_KEY = 'render_transparent'
PARTS_LIST_KEY = 'parts_list'


EXPORT_STL_DEFAULT_VALUE = True
STL_SUB_PATH_DEFAULT_VALUE = '/stl'
EXPORT_ZSB_DEFAULT_VALUE = True
ZSB_SUB_PATH_DEFAULT_VALUE = '/zsb'
EXPORT_FULL_ZSB_DEFAULT_VALUE = True
EXPORT_FULL_ZSB_NAME_DEFAULT_VALUE = 'full'
EXPORT_PNG_DEFAULT_VALUE = True
PNG_SUB_PATH_DEFAULT_VALUE = '/png'
IMAGE_WIDTH_DEFAULT_VALUE = 800
IMAGE_HEIGHT_DEFAULT_VALUE = 600
IMAGE_MAX_SIZE = 8000  # max. width/height in pixels offered in the dialog
VISUALIZATION_MODE_DEFAULT_VALUE = 'current'  # see commands/visualization.py
ZOOM_TO_FIT_DEFAULT_VALUE = True
TRANSPARENT_BACKGROUND_DEFAULT_VALUE = False
ORIENT_DEFAULT_VALUE = True
EXPORT_RENDER_DEFAULT_VALUE = True
RENDER_SUB_PATH_DEFAULT_VALUE = '/rendering'
RENDER_WIDTH_DEFAULT_VALUE = 800
RENDER_HEIGHT_DEFAULT_VALUE = 600
RENDER_MIN_SIZE, RENDER_MAX_SIZE = 108, 4000  # limits of Fusion's renderer
RENDER_QUALITY_DEFAULT_VALUE = 75  # 25 to 100; 75 is "Final" in Fusion, 100 "Excellent"
RENDER_TRANSPARENT_DEFAULT_VALUE = True



# ***Ignore Below this line unless you are sure***
lib_dir = 'lib'
app_path = os.path.dirname(os.path.abspath(__file__))
lib_path = os.path.join(app_path, lib_dir, '')