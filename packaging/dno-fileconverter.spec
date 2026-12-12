Name:           dno-fileconverter
Version:        0.1.0
Release:        1
Summary:        Локальная конвертация файлов и инструменты PDF
License:        LicenseRef-Unspecified
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
Requires:       /usr/bin/python3
Requires:       python3 >= 3.9
Requires:       python3dist(pyqt5) >= 5.15
Requires:       /usr/bin/file
Recommends:     python3dist(pypdf) >= 4.3
Recommends:     python3dist(pillow) >= 9.1
Recommends:     python3dist(reportlab)
Recommends:     python3dist(cryptography)
Recommends:     /usr/bin/pdftoppm
Recommends:     /usr/bin/pdftotext

%description
Конвертер документов, изображений и мультимедиа для KDE Plasma.
Дополнительные движки подключаются по мере установки.

%prep
%setup -q

%build

%install
install -d %{buildroot}%{_datadir}/%{name}/dno
install -m 644 dno/*.py dno/results.json %{buildroot}%{_datadir}/%{name}/dno/
install -Dm 755 packaging/%{name} %{buildroot}%{_bindir}/%{name}
install -Dm 644 packaging/%{name}.desktop %{buildroot}%{_datadir}/applications/%{name}.desktop
install -Dm 644 packaging/dno-actions.desktop %{buildroot}%{_datadir}/kio/servicemenus/dno-actions.desktop
install -Dm 644 packaging/%{name}.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg

%check
python3 -m compileall -q dno

%files
%doc README.md docs
%{_bindir}/%{name}
%{_datadir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/kio/servicemenus/dno-actions.desktop
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
