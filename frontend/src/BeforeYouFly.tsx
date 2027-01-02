export default function BeforeYouFly() {
  return (
    <section className="panel before-fly flight-only" id="before-you-fly" data-testid="before-you-fly">
      <p className="eyebrow">Before you fly</p>
      <h2>Checklist for domestic flights</h2>
      <ul className="before-list">
        <li>
          <strong>Carry your original CNIC or passport.</strong> Fly Jinnah says an identification document is required for every passenger on domestic routes, including infants.{" "}
          <a href="https://www.flyjinnah.com/en/Help/FAQs/Frequently-asked-questions/At-the-Airport/Check-in-procedures" target="_blank" rel="noopener noreferrer">Fly Jinnah check-in rules</a>
          <br /><span className="muted text-sm">Apna asli CNIC ya passport saath rakhein.</span>
        </li>
        <li>
          <strong>Reporting time:</strong> Airblue opens domestic check-in 2.5 hours before departure, and counters close 45 minutes before. Fly Jinnah opens domestic counters 2 hours before and closes them 45 minutes before. Other airlines may differ.{" "}
          <a href="https://www.airblue.com/flightinfo/ticketterms/" target="_blank" rel="noopener noreferrer">Airblue travel info</a>{" · "}
          <a href="https://www.flyjinnah.com/en/Help/FAQs/Frequently-asked-questions/At-the-Airport/Check-in-procedures" target="_blank" rel="noopener noreferrer">Fly Jinnah check-in rules</a>
          <br /><span className="muted text-sm">Airport jaldi pohanchein; counter band hone se pehle check-in karein.</span>
        </li>
        <li>
          <strong>Power banks:</strong> AirSial's conditions of carriage allow only 2 power banks of 100 watts or less, in the cabin, and not packed in checked bags. Rules can differ by airline.{" "}
          <a href="https://www.airsial.com/general_documents/AirSial_Conditions_of_Carriage.01092026.pdf" target="_blank" rel="noopener noreferrer">AirSial conditions of carriage (PDF)</a>
        </li>
        <li>
          <strong>Check your booking (PNR):</strong>{" "}
          <a href="https://www.airblue.com/flightinfo/ticketterms/" target="_blank" rel="noopener noreferrer">Airblue Manage Booking</a>{" · "}
          <a href="https://www.flyjinnah.com/en/manage" target="_blank" rel="noopener noreferrer">Fly Jinnah Manage Booking</a>{" · "}
          <a href="https://www.piac.com.pk/" target="_blank" rel="noopener noreferrer">PIA official site</a>{" · "}
          <a href="https://www.airsial.com/" target="_blank" rel="noopener noreferrer">AirSial official site</a>
        </li>
      </ul>
    </section>
  );
}
