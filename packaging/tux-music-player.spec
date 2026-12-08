Name:           tux-music-player
Version:        %{app_version}
Release:        %{app_release}
Summary:        Desktop music player for Navidrome and local libraries
License:        GPL-3.0-only
URL:            https://github.com/blakkguard/tux-music-player
BuildArch:      noarch
Requires:       python3
Requires:       python3-pyqt6
Requires:       python3-keyring
Requires:       python3-dbus-next
Requires:       /usr/bin/ffplay
Requires:       /usr/bin/ffprobe

%description
Tuxedo Music Player is an artist-first Qt 6 player for local music and
Navidrome or other Subsonic-compatible servers.

%install
install -d %{buildroot}%{_prefix}/lib/%{name}
install -m 0644 "%{_sourcedir}"/*.py %{buildroot}%{_prefix}/lib/%{name}/
install -Dpm 0755 "%{_sourcedir}/packaging/launcher" %{buildroot}%{_bindir}/%{name}
install -Dpm 0644 "%{_sourcedir}/packaging/%{name}.desktop" %{buildroot}%{_datadir}/applications/%{name}.desktop
install -Dpm 0644 "%{_sourcedir}/packaging/%{name}.svg" %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
install -Dpm 0644 "%{_sourcedir}/README.md" %{buildroot}%{_docdir}/%{name}/README.md
install -Dpm 0644 "%{_sourcedir}/LICENSE" %{buildroot}%{_licensedir}/%{name}/LICENSE

%files
%{_bindir}/%{name}
%{_prefix}/lib/%{name}/
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
%doc %{_docdir}/%{name}/README.md
%license %{_licensedir}/%{name}/LICENSE
