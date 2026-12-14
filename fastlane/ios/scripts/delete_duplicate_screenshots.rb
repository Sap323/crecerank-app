#!/usr/bin/env ruby
# Removes duplicate App Store screenshots (index >= 4) for given locales.
# Used when deliver's verification retry re-uploads the same 4 screenshots.

require "spaceship"

APP_ID = "com.crecerank.app"
VERSION = "1.1"
LOCALES = ARGV.empty? ? %w[fr-FR it pt-BR] : ARGV

Spaceship::ConnectAPI.login
app = Spaceship::ConnectAPI::App.find(APP_ID)
version = app.get_edit_app_store_version(platform: Spaceship::ConnectAPI::Platform::IOS)
raise "Version #{VERSION} not found" unless version.version_string == VERSION

localizations = version.get_app_store_version_localizations

LOCALES.each do |locale|
  loc = localizations.find { |l| l.locale == locale }
  unless loc
    warn "Locale #{locale}: not found"
    next
  end

  sets = loc.get_app_screenshot_sets
  iphone67 = sets.find { |s| s.screenshot_display_type == "APP_IPHONE_67" }
  unless iphone67
    warn "Locale #{locale}: no APP_IPHONE_67 set"
    next
  end

  screenshots = (iphone67.app_screenshots || []).sort_by(&:file_name)
  puts "Locale #{locale}: #{screenshots.size} screenshot(s)"

  duplicates = screenshots
    .group_by(&:file_name)
    .flat_map { |_name, group| group.drop(1) }
  if duplicates.empty?
    puts "  nothing to delete"
    next
  end

  duplicates.each do |shot|
    puts "  deleting #{shot.file_name}"
    shot.delete!
  end
end

puts "Done."
