Add-Type -AssemblyName PresentationFramework
[xml]$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" Title="Kitan AI Studio" Height="600" Width="900" Background="#101117" Foreground="#E8EAF2">
<Grid Margin="24"><Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/></Grid.RowDefinitions>
<StackPanel><TextBlock Text="KITAN AI STUDIO" FontSize="28" FontWeight="SemiBold"/><TextBlock Text="FL Studio control center" Foreground="#8E93A8"/></StackPanel>
<TextBlock Grid.Row="1" Text="Kitan AI Studio" FontSize="90" Foreground="#202333" HorizontalAlignment="Right" VerticalAlignment="Bottom"/>
</Grid></Window>
'@
$reader = New-Object System.Xml.XmlNodeReader $xaml
$window = [Windows.Markup.XamlReader]::Load($reader)
$null = $window.ShowDialog()
